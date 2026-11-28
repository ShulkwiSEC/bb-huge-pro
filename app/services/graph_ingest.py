"""Hunt-graph ingest adapters that turn raw evidence into typed facts.

Today: the `http_pairs` adapter. It reads `message/http` artifacts (the text `bb_attach_http_pair`
writes), and emits data-flow facts the chain rules later join on:

    endpoint -ACCEPTS_PARAM-> data_field          (a request sent this parameter)
    endpoint -RETURNS_FIELD-> data_field          (a response contained this field)
    endpoint -LEAKS_FIELD_FROM_INPUT-> data_field (given input X, the response contained identifier Y)
    artifact -EVIDENCES-> endpoint, identity -EXERCISED-> endpoint

REDACTION GUARANTEE (read before changing anything here): this module stores NAMES, JSON paths,
parameter locations, value SHAPES (uuid/email/jwt/...), HTTP status, and the artifact id. It never
returns or stores a header value (only header NAMES are inspected, plus Host and Content-Type), a
request/response body, a query value, or an identifier value. The "does the response merely echo my
input" check is done inside `parse_http_pair` by comparing short hashes in memory; the values are
dropped before the function returns. tests/test_graph_ingest.py and tests/test_graph_kg.py assert
that a uuid value, a password, an OTP and a bearer token occur in no stored row or generated file.

Import note: `recon_graph` imports this module at load time, so everything that needs
`recon_graph` (`_ref`, `_naive_utc`, models) is imported lazily inside the functions below.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from app.services import graph_ontology as ont

MAX_PAIRS = 1000                 # newest message/http artifacts read per rebuild
MAX_PAIR_BYTES = 256 * 1024      # larger exchanges are skipped (a bounded parse, not a memory risk)
MAX_NAMES = 40                   # names kept per request / response
MAX_NODE_NAMES = 8               # raw spellings remembered on a data_field node
MAX_PAIR_FIELDS = 20             # classified data_field names one pair may add per direction (request / response)
CREDENTIAL_HEADERS = frozenset({"authorization", "cookie", "proxy-authorization"})
# Container keys kept verbatim in a stored response path (anything else is shown as `[*]`, see _walk_response).
STRUCTURAL_KEYS = frozenset({"data", "user", "users", "profile", "account", "accounts", "result", "results", "items",
                             "attributes", "meta", "response", "payload", "record", "records", "member", "members",
                             "customer", "session", "details", "info", "content", "body", "item", "owner"})
NO_AUTH_WORDS = frozenset({"", "none", "no", "unauthenticated", "anonymous", "public"})

_REQUEST_LINE = re.compile(r"^([A-Za-z]{3,10}) (.+?) HTTP/\d(?:\.\d)?$")
_RESPONSE_LINE = re.compile(r"^HTTP/\d(?:\.\d)?(?: (\d{3}))?")
_TRAILER = re.compile(r"^(Account|Auth|Occurred at): ?(.*)$")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_FORM_BODY = re.compile(r"^[^\s=&]+=[^\s]*(?:&[^\s=&]+=[^\s]*)*$")
_UUID_SEG = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_HEX_SEG = re.compile(r"^[0-9a-f]{16,}$", re.I)
_TOKENISH_SEG = re.compile(r"^(?=.*\d)(?=.*[A-Za-z])[A-Za-z0-9_-]{24,}$")


def _opaque_segment(seg: str) -> bool:
    """Heuristic: does this path segment look like a secret/identifier rather than a static route word?

    Opaque when it is all digits, a UUID, 16+ hex, 24+ letters/digits mixed, or (the short-token cases a
    reset/verify/invite link uses) 8+ chars of `[A-Za-z0-9_-]` that either hold a digit together with a
    second digit or an uppercase letter, or are 16+ letters with no separator. Real route words
    (`recover`, `v2`, `oauth2`, `notifications`, `getUserProfile`) stay literal.
    ponytail: heuristic with a known ceiling: a 12-char letters-only token (`kQzRtWvXyLmN`) is not
    caught, and a static word with two digits and 8+ chars (`base64-decode`) is templated. Upgrade path:
    a per-host static-word allowlist learned from DB endpoint rows.
    """
    if not seg:
        return False
    if seg.isdigit() or _UUID_SEG.match(seg) or _HEX_SEG.match(seg) or _TOKENISH_SEG.match(seg):
        return True
    if len(seg) < 8 or not re.fullmatch(r"[A-Za-z0-9_-]+", seg):
        return False
    digits = sum(c.isdigit() for c in seg)
    if digits:
        return digits >= 2 or any(c.isupper() for c in seg)
    return len(seg) >= 16 and seg.isalpha()


def template_path(path: str) -> str:
    """Replace identifier-looking path segments with `{id}` so `/users/7` and `/users/9` are one endpoint.

    Why: the templated path becomes the endpoint node key, label and every edge ref, so a secret left in
    a path (a password-reset / verify / invite token) would be stored verbatim in the graph, the jsonl
    mirror, the UI and chain text. Redaction therefore happens HERE, before any key is formed.
    Templated: see `_opaque_segment` (digits, UUIDs, hex, long or mixed-case/digit tokens, long
    letters-only tokens). The query string never enters the path. Edge cases: empty path -> `/`; a
    literal `{id}` segment is left alone (idempotent); a trailing slash is preserved so `/a/` and `/a`
    stay distinct like the DB endpoint rows.
    """
    path = (path or "/").split("?")[0].split("#")[0] or "/"
    templated = "/".join("{id}" if _opaque_segment(seg) else seg for seg in path.split("/"))
    return templated if templated.startswith("/") else "/" + templated


def _value_hash(value) -> str:
    """Short in-memory fingerprint of a value for the echo check; never stored or returned."""
    return hashlib.sha1(str(value).strip().lower().encode("utf-8", "replace")).hexdigest()[:16]


def _scalar(value) -> bool:
    """True for str/int/float (not bool/None): the leaf values that can carry an identifier."""
    return isinstance(value, (str, int, float)) and not isinstance(value, bool) and value != ""


def _walk_request(obj, depth: int, names: list, hashes: set) -> None:
    """Collect dict KEY names (depth <= 3, first element of a list) and hashes of scalar values.

    Why hashes: so the response walker can tell an echoed input from a real leak without the value
    ever leaving this module. Values shorter than 2 chars are not hashed (an echoed `1` is noise
    and would suppress real numeric ids).
    """
    if depth > 3 or len(names) >= MAX_NAMES:
        return
    if isinstance(obj, list):
        if obj:
            # A list directly inside a list consumes a depth level: otherwise `[[[[...]]]]` (valid JSON,
            # ~5000 deep parses fine) recursed without bound and raised RecursionError out of the rebuild.
            _walk_request(obj[0], depth + isinstance(obj[0], list), names, hashes)
        return
    if not isinstance(obj, dict):
        return
    for key, value in obj.items():
        if not isinstance(key, str) or len(names) >= MAX_NAMES:
            continue
        if key not in names:
            names.append(key)
        if _scalar(value):
            if len(str(value)) >= 2:
                hashes.add(_value_hash(value))
        else:
            _walk_request(value, depth + 1, names, hashes)


def _walk_response(obj, path: str, depth: int, out: list, hashes: set) -> None:
    """Collect `(json_path, name, shape, echoes_input)` for scalar leaves (depth <= 4, first list element).

    Only leaves are listed (a container key like `user` is not a field). `echoes_input` is True when
    the value's hash equals the hash of any request input value, so `{"username": "alice"}` in answer
    to `?username=alice` is flagged and can never be reported as a leak. At most MAX_NAMES leaves.
    Redaction details: container keys outside STRUCTURAL_KEYS render as `[*]` (a map keyed by a username
    must not put it in a stored path), and a token-class leaf whose value is not `ont.token_like`
    (`{"code": 200}`, `{"code": "OK"}`) is dropped because it is an envelope status, not a leaked secret.
    """
    if depth > 4 or len(out) >= MAX_NAMES:
        return
    if isinstance(obj, list):
        if obj:
            # Nested lists consume depth (see _walk_request): bounds recursion on `[[[[...]]]]` bodies.
            _walk_response(obj[0], f"{path}[0]", depth + isinstance(obj[0], list), out, hashes)
        return
    if not isinstance(obj, dict):
        return
    for key, value in obj.items():
        if not isinstance(key, str) or len(out) >= MAX_NAMES:
            continue
        if isinstance(value, (dict, list)):
            # A container key can be DATA (a map keyed by username/uuid/id: {"users": {"alice": {...}}}),
            # and the path is stored on edges. Only keys from a small structural vocabulary (or ones that
            # classify as a field name) are kept; every other container key becomes the wildcard `[*]`,
            # so no identifier value can reach a stored row through a path. Costs path precision only.
            data_like = key.lower() not in STRUCTURAL_KEYS and not ont.field_key(key)[1]
            _walk_response(value, f"{path}[*]" if data_like else f"{path}.{key}", depth + 1, out, hashes)
        elif _scalar(value):
            # Leaf key: kept in the path only if it classifies (callers drop unclassified leaves), but a
            # classified key is a vetted field name, never a value. Plain identifiers use dot form.
            here = f"{path}.{key}" if _IDENT.match(key) else f"{path}['{key[:40]}']"
            if ont.field_key(key)[1] == "token" and not ont.token_like(value):
                continue  # `{"code": 200}` / `{"code": "OK"}` is an envelope status, not a leaked secret; a bare token-class leak would forge a chain
            out.append((here, key, ont.value_shape(value), len(str(value)) >= 2 and _value_hash(value) in hashes))


def _loads(text: str):
    """json.loads that returns None (not an exception) for non-JSON or absurdly deep input."""
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


def _split_headers(lines: list) -> tuple[dict, list]:
    """Split `[headers..., "", body...]` into ({lower-name: value}, body_lines). Value is kept only for the caller to filter."""
    headers: dict[str, str] = {}
    body: list = []
    for index, line in enumerate(lines):
        if line == "":
            body = lines[index + 1:]
            break
        name, sep, value = line.partition(":")
        if sep and name.strip():
            headers.setdefault(name.strip().lower(), value.strip())
    return headers, body


def parse_http_pair(text) -> dict | None:
    """Parse the text `bb_attach_http_pair` writes into a value-free summary, or None when unusable.

    Layout handled (mcp_server.py): request line, headers, blank, optional body, blank,
    `### Response`, `HTTP/1.1 <status>`, headers, blank, optional body, then blank-separated
    `Account:` / `Auth:` / `Occurred at:` trailers. Trailers are stripped from the TAIL first (each must be
    preceded by a blank line), so a body that mentions "Account:" mid-text is not mistaken for one.

    Returns `{method, host, path, path_template, query_names, body_names, body_kind, status,
    response_fields [(json_path, name, shape, echoes_input)], account, auth_type, occurred_at,
    credentialed}`. `path` (query stripped) exists only so the caller can match a DB endpoint exactly;
    it must not be stored. `host` is the URL host, else the Host header, else None (port stripped).
    `credentialed` is True when an Authorization/Cookie/Proxy-Authorization header NAME is present or the
    Auth trailer is a real value. Header VALUES (except Host/Content-Type), bodies and query values are
    dropped before returning (see the module redaction guarantee).

    None for: non-str/empty text, text over MAX_PAIR_BYTES, NUL bytes (binary), or a first line that is
    not `METHOD target HTTP/x`. Never raises. A response that is HTML or otherwise non-JSON gives an
    empty `response_fields`; a missing `### Response` section gives `status None`.
    """
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_PAIR_BYTES or "\x00" in text:
        return None
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    trailers: dict[str, str] = {}
    while len(lines) >= 2 and lines[-2] == "" and (m := _TRAILER.match(lines[-1])):
        trailers.setdefault(m.group(1), m.group(2).strip())
        del lines[-2:]
    marker = next((i for i, line in enumerate(lines) if i > 0 and line.strip() == "### Response" and lines[i - 1] == ""), None)
    request_lines = lines[:marker - 1] if marker else lines
    response_lines = lines[marker + 1:] if marker else []
    if not request_lines:
        return None
    first = _REQUEST_LINE.match(request_lines[0].strip())
    if not first:
        return None
    method, target = first.group(1).upper(), first.group(2).strip()
    try:
        parts = urlsplit(target)
        url_host = parts.hostname
    except ValueError:
        return None
    req_headers, req_body_lines = _split_headers(request_lines[1:])
    host = (url_host or re.sub(r":\d+$", "", req_headers.get("host", "")) or "").lower() or None
    path = parts.path or "/"
    hashes: set = set()
    query_pairs = parse_qsl(parts.query, keep_blank_values=True)
    query_names: list = []
    for name, value in query_pairs:
        if name and name not in query_names and len(query_names) < MAX_NAMES:
            query_names.append(name)
        if len(value) >= 2:
            hashes.add(_value_hash(value))
    body_text = "\n".join(req_body_lines).strip()
    body_names: list = []
    body_kind = None
    if body_text:
        ctype = req_headers.get("content-type", "").lower()
        data = _loads(body_text) if body_text[0] in "{[" or "json" in ctype else None
        if isinstance(data, (dict, list)):
            body_kind = "json"
            _walk_request(data, 1, body_names, hashes)
        elif "x-www-form-urlencoded" in ctype or _FORM_BODY.match(body_text):
            body_kind = "form"
            for name, value in parse_qsl(body_text, keep_blank_values=True):
                if name and name not in body_names and len(body_names) < MAX_NAMES:
                    body_names.append(name)
                if len(value) >= 2:
                    hashes.add(_value_hash(value))
    status = None
    fields: list = []
    if response_lines:
        status_match = _RESPONSE_LINE.match(response_lines[0].strip())
        if status_match and status_match.group(1):
            status = int(status_match.group(1))
        _resp_headers, resp_body_lines = _split_headers(response_lines[1:])
        resp_text = "\n".join(resp_body_lines).strip()
        if resp_text[:1] in ("{", "["):
            data = _loads(resp_text)
            if isinstance(data, (dict, list)):
                _walk_response(data, "$", 1, fields, hashes)
    auth_type = trailers.get("Auth", "")
    credentialed = bool(CREDENTIAL_HEADERS & set(req_headers)) or auth_type.strip().lower() not in NO_AUTH_WORDS
    return {
        "method": method, "host": host, "path": path, "path_template": template_path(path),
        "query_names": query_names, "body_names": body_names, "body_kind": body_kind,
        "status": status, "response_fields": fields, "account": trailers.get("Account") or None,
        "auth_type": auth_type or None, "occurred_at": trailers.get("Occurred at") or None,
        "credentialed": credentialed,
    }


def field_node(g, name, source: str, **meta) -> str | None:
    """Create/merge the `data_field:<key>` node for a raw name; return its ref, or None if it does not classify.

    Why a helper: pair names and ReconEntry parameters must land on the SAME node and accumulate raw
    spellings in `metadata.names` (capped at MAX_NODE_NAMES; `g.node` would otherwise overwrite the list).
    Stores only the name, never a value. An unclassifiable name (`id`, `page`, `new_password`) returns None
    and the caller keeps it elsewhere (endpoint metadata) or ignores it.
    """
    key, klass = ont.field_key(name)
    if not klass:
        return None
    ref = f"data_field:{key}"
    current = g.nodes.get(ref)
    names = list(current["metadata"].get("names", [])) if current else []
    raw = str(name).strip()[:64]
    if raw and raw not in names and len(names) < MAX_NODE_NAMES:
        names.append(raw)
    return g.node(ref, "data_field", key, key, "observed", source, semantic_class=klass, names=names, **meta)


def endpoint_index(g, hosts: set) -> dict:
    """Index the DB/portal endpoint nodes already in `g` for the given host keys.

    Returns `{(METHOD, host): {"paths": {path: ref}, "templates": None}}`; the per-path template map is
    built lazily by `canonical_endpoint` (templating 300k paths for a host no pair touches is wasted work).
    One pass over `g.nodes`; endpoint keys are `host + path`, so the path is `key[len(host):]` exactly.
    """
    index: dict = {}
    for ref, node in g.nodes.items():
        if node["kind"] != "endpoint":
            continue
        host = node["key"].partition("/")[0]
        if host in hosts:
            method = node["label"].partition(" ")[0]
            index.setdefault((method, host), {"paths": {}, "templates": None})["paths"][node["key"][len(host):]] = ref
    return index


def canonical_endpoint(g, index: dict, method: str, host: str, path: str, template: str) -> tuple[str, bool]:
    """Resolve a pair's request to an endpoint node ref; returns `(ref, created)`.

    Resolution order (entity resolution by key equality only, near matches are never merged):
    1. exact raw path match on a DB endpoint of the same method+host;
    2. a UNIQUE endpoint whose templated path equals this pair's template (`/users/1` row serves a
       `/users/7` pair);
    3. otherwise a new templated node `endpoint:METHOD host/users/{id}`.
    Ambiguity (two DB rows `/users/1`, `/users/2` both template to `/users/{id}`) deliberately falls to 3:
    guessing which row the pair belongs to would attach evidence to the wrong endpoint. The created node
    is added to the index so later pairs of the same shape reuse it.
    """
    from app.services.recon_graph import _ref

    entry = index.setdefault((method, host), {"paths": {}, "templates": None})
    paths = entry["paths"]
    if path in paths:
        return paths[path], False
    if template in paths:
        return paths[template], False
    if entry["templates"] is None:
        entry["templates"] = {}
        for known, known_ref in paths.items():
            entry["templates"].setdefault(template_path(known), []).append(known_ref)
    matches = entry["templates"].get(template, [])
    if len(matches) == 1:
        return matches[0], False
    ref = g.node(_ref("endpoint", f"{method} {host}{template}"), "endpoint", f"{host}{template}",
                 f"{method} {host}{template}", "observed", "http_pair", discovered_by="http_pair")
    paths[template] = ref
    entry["templates"].setdefault(template, []).append(ref)
    return ref, True


def _read_pair(artifact, root: Path) -> tuple[str | None, str | None]:
    """Read one pair file; returns `(text, None)` or `(None, skip_reason)`.

    Why the checks: `Artifact.path` is stored data, so it is resolved and must stay under UPLOAD_FOLDER
    (a tampered row must not make the graph read arbitrary files). Reasons: `outside_upload_folder`,
    `missing_file`, `too_large`. Reads at most MAX_PAIR_BYTES + 1 bytes, so an oversized file is detected
    without loading it. Undecodable bytes are replaced, never raised.
    """
    path = Path(artifact.path or "")
    if not path.is_absolute():
        path = root / path
    try:
        resolved = path.resolve()
        resolved.relative_to(root)
    except (OSError, RuntimeError, ValueError):
        return None, "outside_upload_folder"
    try:
        with resolved.open("rb") as handle:
            raw = handle.read(MAX_PAIR_BYTES + 1)
    except OSError:
        return None, "missing_file"
    if len(raw) > MAX_PAIR_BYTES:
        return None, "too_large"
    return raw.decode("utf-8", errors="replace"), None


def _skip(g, artifact, artifact_ref: str, reason: str) -> None:
    """Record why a pair produced no facts: `pair_skipped` on the artifact node plus a counter in rebuild stats."""
    g.node(artifact_ref, "artifact", artifact.id, artifact.original_name, "observed", "http_pair", pair_skipped=reason)
    g.stats[f"http_pairs_skipped_{reason}"] = g.stats.get(f"http_pairs_skipped_{reason}", 0) + 1


def ingest_http_pairs(g, program, recon) -> None:
    """The `http_pairs` adapter: turn the newest MAX_PAIRS `message/http` artifacts into typed facts.

    Why: today the graph knows an endpoint exists, not what flows through it. A pair shows which
    parameters a request carried, which fields the response returned, and (the valuable case) that a
    response to a request with input X contained an identifier Y. The chain rules (a later slice) join
    those facts across endpoints and hosts.

    Per pair (the pair's host MUST already be a host node, so out-of-scope/third-party hosts never
    become nodes; otherwise the artifact node gets `pair_skipped`):
    - `ACCEPTS_PARAM` / `RETURNS_FIELD` for every name that classifies via `ont.field_key` (at most
      MAX_PAIR_FIELDS per direction, so a hostile response full of distinct keys cannot flood the graph;
      a token-class leaf must also be `ont.token_like`, see `_walk_response`);
    - `LEAKS_FIELD_FROM_INPUT` only when the status is 2xx, a request input has a class in INPUT_CLASSES,
      a response field has a class in LEAK_CLASSES, the keys AND classes differ, and the response value
      is not an echo of any input. Confidence 0.85 anonymous / 0.70 credentialed. There is deliberately
      no "single unclassified input" fallback: a guess here becomes a false attack chain later.
      The claim is only "this response contained that identifier given that input", not a vulnerability;
    - `artifact -EVIDENCES-> endpoint` and, when `Account:` matches an Identity label, `EXERCISED`.
    All edges cite `portal:artifact:<id>`, carry `valid_at` = the pair's `Occurred at:` (else upload time)
    and `details.episode = http_pair:artifact:<id>@<sha12>`.

    Edge cases: missing/oversized/outside-upload files and unparseable text are skipped and counted in
    `g.stats` (`http_pairs_skipped_<reason>`), never raised; more than MAX_PAIRS pairs reports
    `http_pairs_truncated`. Re-running on identical content is a no-op (deterministic keys). Read-only
    on the DB; writes only through `g.node`/`g.edge`. See the module docstring for the redaction guarantee.
    """
    from flask import current_app

    from app.models import Artifact
    from app.services.recon_graph import _naive_utc, _ref

    root = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    query = Artifact.query.filter_by(program_id=program.id, media_type="message/http")
    total = query.count()
    rows = sorted(query.order_by(Artifact.id.desc()).limit(MAX_PAIRS).all(), key=lambda a: a.id)
    if total > MAX_PAIRS:
        g.stats["http_pairs_truncated"] = total - MAX_PAIRS

    parsed = []
    for artifact in rows:
        artifact_ref = _ref("artifact", artifact.id)
        text, reason = _read_pair(artifact, root)
        pair = parse_http_pair(text) if reason is None else None
        host_ref = None
        if reason is None and pair is None:
            reason = "unparseable"
        elif reason is None and not pair["host"]:
            reason = "no_host"
        elif reason is None:
            host_ref = g.known_host(pair["host"])
            reason = None if host_ref else "host_not_in_graph"
        if reason:
            _skip(g, artifact, artifact_ref, reason)
            continue
        parsed.append((artifact, artifact_ref, pair, host_ref))
    if not parsed:  # stats stay empty when there is nothing to report (other adapters' stats are asserted exactly)
        return
    g.stats["http_pairs_ingested"] = len(parsed)

    hosts = {g.nodes[host_ref]["key"] for _a, _r, _p, host_ref in parsed}
    index = endpoint_index(g, hosts)
    identities: dict = {}
    for ref, node in g.nodes.items():
        if node["kind"] == "identity":
            identities.setdefault(node["label"], ref)

    for artifact, artifact_ref, pair, host_ref in parsed:
        host, status, credentialed = g.nodes[host_ref]["key"], pair["status"], pair["credentialed"]
        endpoint, created = canonical_endpoint(g, index, pair["method"], host, pair["path"], pair["path_template"])
        evidence = f"portal:artifact:{artifact.id}"
        sha = (artifact.sha256 or "")[:12]
        episode = f"http_pair:artifact:{artifact.id}" + (f"@{sha}" if sha else "")
        occurred = _naive_utc(pair["occurred_at"])
        valid_at = occurred or _naive_utc(artifact.uploaded_at)
        common = {"valid_at": valid_at, "episode": episode}
        if created:
            g.edge(host_ref, "serves", endpoint, "observed", evidence, reason="Endpoint seen in an attached HTTP exchange", **common)

        inputs: dict = {}  # field key -> class, for request inputs that can select a record
        taken = 0  # classified request fields kept so far; MAX_PAIR_FIELDS bounds hostile key floods
        for names, location in ((pair["query_names"], "query"), (pair["body_names"], "form" if pair["body_kind"] == "form" else "body")):
            for name in names:
                if taken >= MAX_PAIR_FIELDS or not (field := field_node(g, name, "http_pair")):
                    continue
                taken += 1
                props = {"param": name, "location": location}
                if credentialed:
                    props["authenticated"] = True
                g.edge(endpoint, "ACCEPTS_PARAM", field, "observed", evidence, props=props, confidence=0.9, **common)
                key, klass = ont.field_key(name)
                if klass in ont.INPUT_CLASSES:
                    inputs[key] = klass

        outputs = []  # (key, class, json_path, shape, echoes_input, field_ref)
        for json_path, name, shape, echoes in pair["response_fields"]:
            if len(outputs) >= MAX_PAIR_FIELDS or not (field := field_node(g, name, "http_pair")):
                continue
            props = {"field": name, "path": json_path, "status": status, "shape": shape}
            g.edge(endpoint, "RETURNS_FIELD", field, "observed", evidence, props=props, confidence=0.9, **common)
            key, klass = ont.field_key(name)
            outputs.append((key, klass, json_path, shape, echoes, field))

        if status is not None and 200 <= status < 300:
            for in_key, in_class in inputs.items():
                for out_key, out_class, json_path, shape, echoes, field in outputs:
                    if out_class in ont.LEAK_CLASSES and in_key != out_key and in_class != out_class and not echoes:
                        g.edge(endpoint, "LEAKS_FIELD_FROM_INPUT", field, "observed", evidence,
                               props={"input": in_key, "leaks": out_key, "response_path": json_path, "shape": shape,
                                      "status": status, "auth": "credentialed" if credentialed else "none"},
                               confidence=0.70 if credentialed else 0.85,
                               confidence_reason=("credentialed request returned the identifier" if credentialed
                                                  else "anonymous request returned the identifier"), **common)

        evidence_props = {"kind": "http_pair", "status": status,
                          "occurred_at": occurred.isoformat() if occurred else None}
        g.edge(artifact_ref, "EVIDENCES", endpoint, "observed", evidence, props=evidence_props, confidence=0.9, **common)
        identity = identities.get(pair["account"]) if pair["account"] else None
        if identity:
            g.edge(identity, "EXERCISED", endpoint, "observed", evidence, props={"via": "http_pair"}, confidence=0.9, **common)
