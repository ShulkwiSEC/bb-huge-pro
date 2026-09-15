"""Canonical Pattern schema: parse, normalize, validate, and hash.

This module is pure: stdlib + PyYAML only, no Flask/SQLAlchemy import. It turns a
canonical `memory/patterns/*.md` note into a deterministic normalized structure
with stable hashes, and validates it against the schema-v1 contract. The compiler
(`app.pattern_compiler`) is the only thing that writes the derived rows; this
module never touches a database and never executes any content it parses.

Trust boundary: frontmatter is trusted institutional knowledge authored by a
human. There is no `eval`, Jinja, regex execution, or shell here — predicates are
a bounded data AST evaluated later by the matcher, never code.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import re
import uuid
from dataclasses import dataclass, field

import yaml


SCHEMA_VERSION = 1
COMPILER_VERSION = 1

# ── Controlled registries (a change here is a reviewed schema change) ─────────
FACETS = ["structural", "behavioral", "analytical", "testing", "execution"]
STATUSES = ["draft", "active", "deprecated"]
MATURITIES = ["candidate", "experimental", "validated", "mature"]
AUTOMATION_LEVELS = [
    "operator_only",
    "agent_reasoning",
    "agent_assisted",
    "deterministic",
    "conditional",
]
# Only relationships with runtime behavior are first-class (design §6 ontology).
RELATIONS = ["depends_on", "specializes", "generalizes", "conflicts_with", "activates", "supersedes"]
# depends_on/specializes form the composition DAG; a cycle in either is illegal.
ACYCLIC_RELATIONS = ["depends_on", "specializes"]

NODE_KINDS = [
    "actor", "service", "endpoint", "object", "role", "database", "event",
    "state", "component", "interface", "queue", "trust_boundary",
]
EDGE_RELATIONS = [
    "calls", "owns", "creates", "reads", "writes", "renders", "rendered_by",
    "authenticates", "authorizes", "emits", "consumes", "transitions_to",
    "trusts", "contains", "depends_on", "used_by", "stored_in",
]

PREDICATE_BOOL = ["all", "any", "not"]
PREDICATE_LEAVES = ["signal", "field", "exists", "count", "edge"]
PREDICATE_COMPARATORS = ["eq", "in", "contains", "prefix", "suffix", "gte", "lte"]
# `count` yields a non-negative integer, so only numeric comparators apply.
COUNT_COMPARATORS = ["eq", "gte", "lte"]

# Everything a schema-v1 note may declare. Anything else (a typo, or executable-
# looking content such as `actions` before it is supported) is a hard error.
FRONTMATTER_KEYS = {
    "schema_version", "pattern_id", "version", "name", "aliases", "facets", "status",
    "maturity", "review_after", "tags", "signals", "predicate", "graph", "relationships",
    "automation", "required_capabilities", "provenance",
}

TERM_SIGNAL_REQUIRED = "signal_required"
TERM_SIGNAL_OPTIONAL = "signal_optional"
TERM_SIGNAL_NEGATIVE = "signal_negative"
TERM_TAG = "tag"
TERM_FACET = "facet"
TERM_CAPABILITY = "capability"

# ── Limits (bounded parser — a hostile or runaway file fails loudly) ──────────
MAX_FILE_BYTES = 256 * 1024
MAX_FRONTMATTER_LINES_WARN = 200
MAX_NODES = 25
MAX_EDGES = 40
MAX_PREDICATE_DEPTH = 12
MAX_PREDICATE_NODES = 200
MAX_SIGNALS_PER_BUCKET = 64
MAX_ALIASES = 16
MAX_TAGS = 32
MAX_STRING = 512
MAX_PREDICATE_IN = 64

# ── Identifier grammars ───────────────────────────────────────────────────────
PATTERN_ID_RE = re.compile(r"^pat_[0-9a-f]{32}$")
SIGNAL_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$")
TAG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
CAPABILITY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
NODE_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
FIELD_PATH_RE = SIGNAL_RE
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class PatternValidationError(ValueError):
    """One or more schema violations. `errors` is a list of human-readable strings."""

    def __init__(self, errors, source_path=None):
        self.errors = list(errors)
        self.source_path = source_path
        prefix = f"{source_path}: " if source_path else ""
        super().__init__(prefix + "; ".join(self.errors))


@dataclass
class ParsedPattern:
    pattern_id: str
    version: int
    name: str
    status: str
    maturity: str
    automation: str
    facets: list
    aliases: list
    tags: list
    required_capabilities: list
    signals: dict            # {"required": [...], "optional": [{"id","weight"}], "negative": [...]}
    predicate: dict | None   # normalized AST or None
    nodes: list              # [{"key","kind","required"}]
    edges: list              # [{"from","relation","to","from_kind","to_kind","required"}]
    relationships: dict      # {relation: [pattern_id, ...]}
    provenance: list
    review_after: datetime.date | None
    summary: str
    body: str
    schema_version: int
    spec_hash: str
    content_hash: str
    source_path: str | None = None
    warnings: list = field(default_factory=list)


def new_pattern_id() -> str:
    """Stable identity: `pat_` + uuid4 hex, generated once and never derived from path."""
    return "pat_" + uuid.uuid4().hex


def _canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def looks_like_pattern(text: str) -> bool:
    meta, _, _ = _split_frontmatter(text)
    return isinstance(meta, dict) and "pattern_id" in meta


def _split_frontmatter(text: str):
    """Return (meta|None, body, frontmatter_line_count). A note without a leading
    `---` YAML block is not a pattern definition and yields (None, text, 0)."""
    if not text.startswith("---"):
        return None, text, 0
    lines = text.split("\n")
    if lines[0].strip() != "---":
        return None, text, 0
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            raw = "\n".join(lines[1:i])
            body = "\n".join(lines[i + 1:]).lstrip("\n")
            try:
                meta = yaml.safe_load(raw) if raw.strip() else {}
            except yaml.YAMLError as exc:
                raise PatternValidationError([f"invalid YAML frontmatter: {exc}"])
            return meta, body, i - 1
    raise PatternValidationError(["unterminated YAML frontmatter (missing closing '---')"])


def _summary_from_body(body: str) -> str:
    for line in body.split("\n"):
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and not stripped.startswith("[["):
            return stripped[:280]
    return ""


# ── Field-level validators ─────────────────────────────────────────────────────
def _require_str(errors, meta, key, max_len=MAX_STRING):
    value = meta.get(key)
    if not isinstance(value, str) or not value.strip():
        errors.append(f"'{key}' is required and must be a non-empty string")
        return ""
    if len(value) > max_len:
        errors.append(f"'{key}' exceeds {max_len} characters")
    return value.strip()


def _enum(errors, value, allowed, key):
    if value not in allowed:
        errors.append(f"'{key}' must be one of {allowed}, got {value!r}")


def _str_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [v for v in value]
    return [value]


def _validate_ids(errors, values, regex, kind, seen=None):
    ok = []
    for value in values:
        if not isinstance(value, str) or not regex.match(value) or len(value) > MAX_STRING:
            errors.append(f"invalid {kind}: {value!r}")
            continue
        if seen is not None:
            if value in seen:
                errors.append(f"duplicate {kind}: {value!r}")
                continue
            seen.add(value)
        ok.append(value)
    return ok


def _normalize_signals(errors, raw):
    raw = raw or {}
    if not isinstance(raw, dict):
        errors.append("'signals' must be a mapping")
        return {"required": [], "optional": [], "negative": []}

    required = _validate_ids(errors, _str_list(raw.get("required")), SIGNAL_RE, "required signal", set())
    negative = _validate_ids(errors, _str_list(raw.get("negative")), SIGNAL_RE, "negative signal", set())

    optional = []
    opt_seen = set()
    for entry in _str_list(raw.get("optional")):
        if isinstance(entry, str):
            sid, weight = entry, 1
        elif isinstance(entry, dict) and "id" in entry:
            sid = entry.get("id")
            weight = entry.get("weight", 1)
        else:
            errors.append(f"invalid optional signal entry: {entry!r}")
            continue
        if not isinstance(sid, str) or not SIGNAL_RE.match(sid):
            errors.append(f"invalid optional signal id: {sid!r}")
            continue
        if not isinstance(weight, int) or isinstance(weight, bool) or not (1 <= weight <= 100):
            errors.append(f"optional signal {sid!r} weight must be an int 1..100")
            continue
        if sid in opt_seen:
            errors.append(f"duplicate optional signal: {sid!r}")
            continue
        opt_seen.add(sid)
        optional.append({"id": sid, "weight": weight})

    for name, bucket in (("required", required), ("optional", optional), ("negative", negative)):
        if len(bucket) > MAX_SIGNALS_PER_BUCKET:
            errors.append(f"'signals.{name}' exceeds {MAX_SIGNALS_PER_BUCKET} entries")

    return {
        "required": sorted(required),
        "optional": sorted(optional, key=lambda e: e["id"]),
        "negative": sorted(negative),
    }


def _normalize_graph(errors, raw):
    raw = raw or {}
    if not isinstance(raw, dict):
        errors.append("'graph' must be a mapping")
        return [], []

    nodes = []
    node_keys = {}
    for entry in _str_list(raw.get("nodes")):
        if not isinstance(entry, dict) or "key" not in entry or "kind" not in entry:
            errors.append(f"graph node must have 'key' and 'kind': {entry!r}")
            continue
        key, kind = entry.get("key"), entry.get("kind")
        if not isinstance(key, str) or not NODE_KEY_RE.match(key):
            errors.append(f"invalid graph node key: {key!r}")
            continue
        if key in node_keys:
            errors.append(f"duplicate graph node key: {key!r}")
            continue
        _enum(errors, kind, NODE_KINDS, f"node[{key}].kind")
        node = {"key": key, "kind": kind, "required": bool(entry.get("required", False))}
        node_keys[key] = kind
        nodes.append(node)

    edges = []
    for entry in _str_list(raw.get("edges")):
        if not isinstance(entry, dict) or not {"from", "relation", "to"} <= set(entry):
            errors.append(f"graph edge must have 'from','relation','to': {entry!r}")
            continue
        src, rel, dst = entry.get("from"), entry.get("relation"), entry.get("to")
        if src not in node_keys:
            errors.append(f"edge references unknown node {src!r}")
        if dst not in node_keys:
            errors.append(f"edge references unknown node {dst!r}")
        _enum(errors, rel, EDGE_RELATIONS, "edge.relation")
        if src in node_keys and dst in node_keys and rel in EDGE_RELATIONS:
            edges.append({
                "from": src, "relation": rel, "to": dst,
                "from_kind": node_keys[src], "to_kind": node_keys[dst],
                "required": bool(entry.get("required", False)),
            })

    if len(nodes) > MAX_NODES:
        errors.append(f"graph has {len(nodes)} nodes (max {MAX_NODES})")
    if len(edges) > MAX_EDGES:
        errors.append(f"graph has {len(edges)} edges (max {MAX_EDGES})")

    nodes.sort(key=lambda n: n["key"])
    edges.sort(key=lambda e: (e["from"], e["relation"], e["to"]))
    return nodes, edges


def _validate_predicate(errors, node, depth, counter, path="predicate"):
    counter[0] += 1
    if counter[0] > MAX_PREDICATE_NODES:
        errors.append("predicate has too many nodes")
        return
    if depth > MAX_PREDICATE_DEPTH:
        errors.append(f"predicate nesting exceeds depth {MAX_PREDICATE_DEPTH} at {path}")
        return
    if not isinstance(node, dict) or len(node) != 1:
        errors.append(f"predicate node at {path} must be a single-key mapping")
        return
    op = next(iter(node))
    value = node[op]

    if op in ("all", "any"):
        if not isinstance(value, list) or not value:
            errors.append(f"'{op}' at {path} must be a non-empty list")
            return
        for i, child in enumerate(value):
            _validate_predicate(errors, child, depth + 1, counter, f"{path}.{op}[{i}]")
        return
    if op == "not":
        _validate_predicate(errors, value, depth + 1, counter, f"{path}.not")
        return
    if op == "signal":
        if not isinstance(value, str) or not SIGNAL_RE.match(value):
            errors.append(f"invalid signal in predicate at {path}: {value!r}")
        return
    if op == "exists":
        if not isinstance(value, str) or not FIELD_PATH_RE.match(value):
            errors.append(f"invalid 'exists' field path at {path}: {value!r}")
        return
    if op == "edge":
        if not (isinstance(value, list) and len(value) == 3):
            errors.append(f"'edge' at {path} must be [from_kind, relation, to_kind]")
            return
        fk, rel, tk = value
        _enum(errors, fk, NODE_KINDS, f"{path}.edge.from_kind")
        _enum(errors, rel, EDGE_RELATIONS, f"{path}.edge.relation")
        _enum(errors, tk, NODE_KINDS, f"{path}.edge.to_kind")
        return
    if op in ("field", "count"):
        _validate_comparison(errors, op, value, path)
        return
    errors.append(f"unknown predicate operator {op!r} at {path}")


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_scalar(value):
    if isinstance(value, str):
        return len(value) <= MAX_STRING
    return isinstance(value, bool) or _is_number(value)


def _validate_comparison(errors, op, value, path):
    """`{field|count: {path: <field path>, <one comparator>: <typed value>}}`."""
    if not isinstance(value, dict) or "path" not in value:
        errors.append(f"'{op}' at {path} must be a mapping with 'path' and one comparator")
        return
    field_path = value["path"]
    if not isinstance(field_path, str) or not FIELD_PATH_RE.match(field_path):
        errors.append(f"invalid '{op}' path at {path}: {field_path!r}")
    comparators = [k for k in value if k != "path"]
    allowed = COUNT_COMPARATORS if op == "count" else PREDICATE_COMPARATORS
    if len(comparators) != 1 or comparators[0] not in allowed:
        errors.append(f"'{op}' at {path} requires exactly one comparator from {allowed}, got {comparators}")
        return
    comparator = comparators[0]
    operand = value[comparator]
    where = f"{path}.{op}.{comparator}"
    if op == "count":
        if not isinstance(operand, int) or isinstance(operand, bool) or operand < 0:
            errors.append(f"{where} must be a non-negative integer, got {operand!r}")
    elif comparator in ("gte", "lte"):
        if not _is_number(operand):
            errors.append(f"{where} must be a finite number, got {operand!r}")
    elif comparator in ("prefix", "suffix"):
        if not isinstance(operand, str) or not operand or len(operand) > MAX_STRING:
            errors.append(f"{where} must be a non-empty string of at most {MAX_STRING} characters")
    elif comparator == "in":
        if not isinstance(operand, list) or not 1 <= len(operand) <= MAX_PREDICATE_IN:
            errors.append(f"{where} must be a list of 1..{MAX_PREDICATE_IN} scalars")
        elif not all(_is_scalar(v) for v in operand):
            errors.append(f"{where} values must be bounded strings, numbers, or booleans")
        elif len({_canonical_json(_normalize_scalar(v)) for v in operand}) != len(operand):
            errors.append(f"{where} contains duplicate values")
    elif not _is_scalar(operand):  # eq, contains
        errors.append(f"{where} must be a bounded string, number, or boolean, got {operand!r}")


def _normalize_scalar(value):
    # 2 and 2.0 are the same bound; hash them identically.
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _normalize_predicate(node):
    """Deterministic ordering so identical logic hashes identically. `all`/`any`
    children are sorted by canonical form; `not` recurses; leaves pass through."""
    if not isinstance(node, dict) or len(node) != 1:
        return node
    op = next(iter(node))
    value = node[op]
    if op in ("all", "any"):
        children = [_normalize_predicate(c) for c in value]
        children.sort(key=_canonical_json)
        return {op: children}
    if op == "not":
        return {"not": _normalize_predicate(value)}
    if op in ("field", "count"):
        comparator = next(k for k in value if k != "path")
        operand = value[comparator]
        if comparator == "in":
            operand = sorted((_normalize_scalar(v) for v in operand), key=_canonical_json)
        else:
            operand = _normalize_scalar(operand)
        return {op: {"path": value["path"], comparator: operand}}
    return {op: value}


def _validate_relationships(errors, raw):
    raw = raw or {}
    if not isinstance(raw, dict):
        errors.append("'relationships' must be a mapping")
        return {}
    out = {}
    for relation, targets in raw.items():
        if relation not in RELATIONS:
            errors.append(f"unknown relationship {relation!r} (allowed {RELATIONS})")
            continue
        ids = _validate_ids(errors, _str_list(targets), PATTERN_ID_RE, f"{relation} target", set())
        if ids:
            out[relation] = sorted(ids)
    return out


def _parse_review_after(errors, value):
    """Lifecycle metadata: a YAML date or a `YYYY-MM-DD` string. Not in spec_hash."""
    if value is None:
        return None
    if isinstance(value, datetime.datetime):  # a date subclass; a timestamp is not a date
        errors.append(f"'review_after' must be an ISO date (YYYY-MM-DD), got {value!r}")
        return None
    if isinstance(value, datetime.date):
        return value
    if isinstance(value, str) and ISO_DATE_RE.match(value):
        try:
            return datetime.date.fromisoformat(value)
        except ValueError:
            pass
    errors.append(f"'review_after' must be an ISO date (YYYY-MM-DD), got {value!r}")
    return None


def compute_spec_hash(parsed_like: dict) -> str:
    """Hash of the structured matching/relationship/action contract only. Prose,
    aliases, tags, status, and maturity are excluded, so a wording or lifecycle
    edit does not force a semantic `version` bump."""
    spec = {
        "facets": sorted(parsed_like["facets"]),
        "automation": parsed_like["automation"],
        "required_capabilities": sorted(parsed_like["required_capabilities"]),
        "signals": parsed_like["signals"],
        "predicate": parsed_like["predicate"],
        "nodes": parsed_like["nodes"],
        "edges": parsed_like["edges"],
        "relationships": parsed_like["relationships"],
    }
    return hashlib.sha256(_canonical_json(spec).encode()).hexdigest()


def parse_pattern(text: str, source_path: str | None = None) -> ParsedPattern:
    """Parse, normalize, and validate one canonical note. Raises
    PatternValidationError with every problem found (not just the first)."""
    if len(text.encode("utf-8")) > MAX_FILE_BYTES:
        raise PatternValidationError([f"file exceeds {MAX_FILE_BYTES} bytes"], source_path)

    meta, body, fm_lines = _split_frontmatter(text)
    if not isinstance(meta, dict) or "pattern_id" not in meta:
        raise PatternValidationError(["not a pattern definition (no frontmatter with pattern_id)"], source_path)

    errors: list[str] = []
    warnings: list[str] = []
    unknown = sorted(str(k) for k in meta if k not in FRONTMATTER_KEYS)
    if unknown:
        errors.append(f"unknown frontmatter keys {unknown} (allowed {sorted(FRONTMATTER_KEYS)})")
    if fm_lines > MAX_FRONTMATTER_LINES_WARN:
        warnings.append(f"frontmatter is {fm_lines} lines; compose smaller patterns")

    schema_version = meta.get("schema_version")
    if schema_version != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}, got {schema_version!r}")

    pattern_id = meta.get("pattern_id")
    if not isinstance(pattern_id, str) or not PATTERN_ID_RE.match(pattern_id):
        errors.append(f"pattern_id must match pat_<uuid4hex>, got {pattern_id!r}")

    version = meta.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        errors.append(f"'version' must be a positive integer, got {version!r}")

    name = _require_str(errors, meta, "name", 300)

    status = meta.get("status", "draft")
    _enum(errors, status, STATUSES, "status")
    maturity = meta.get("maturity", "candidate")
    _enum(errors, maturity, MATURITIES, "maturity")
    automation = meta.get("automation", "agent_reasoning")
    _enum(errors, automation, AUTOMATION_LEVELS, "automation")

    facets = _str_list(meta.get("facets"))
    if not facets:
        errors.append("'facets' must have at least one value")
    facet_seen = set()
    facets_ok = []
    for facet in facets:
        if facet not in FACETS:
            errors.append(f"unknown facet {facet!r} (allowed {FACETS})")
        elif facet in facet_seen:
            errors.append(f"duplicate facet {facet!r}")
        else:
            facet_seen.add(facet)
            facets_ok.append(facet)

    aliases = _str_list(meta.get("aliases"))
    if len(aliases) > MAX_ALIASES:
        errors.append(f"too many aliases (max {MAX_ALIASES})")
    aliases = [a for a in aliases if isinstance(a, str) and a.strip()][:MAX_ALIASES]

    tags = _str_list(meta.get("tags"))
    if len(tags) > MAX_TAGS:
        errors.append(f"too many tags (max {MAX_TAGS})")
    tags = _validate_ids(errors, tags, TAG_RE, "tag", set())

    capabilities = _validate_ids(
        errors, _str_list(meta.get("required_capabilities")), CAPABILITY_RE, "capability", set()
    )

    signals = _normalize_signals(errors, meta.get("signals"))
    nodes, edges = _normalize_graph(errors, meta.get("graph"))

    predicate = meta.get("predicate")
    if predicate is not None:
        before = len(errors)
        _validate_predicate(errors, predicate, 0, [0])
        if len(errors) == before:  # normalization assumes a valid AST
            predicate = _normalize_predicate(predicate)

    relationships = _validate_relationships(errors, meta.get("relationships"))
    # A pattern may not name itself in an acyclic relationship.
    for relation in ACYCLIC_RELATIONS:
        if isinstance(pattern_id, str) and pattern_id in relationships.get(relation, []):
            errors.append(f"pattern {relation} itself")

    review_after = _parse_review_after(errors, meta.get("review_after"))

    provenance = meta.get("provenance") or []
    if not isinstance(provenance, list):
        errors.append("'provenance' must be a list")
        provenance = []

    if errors:
        raise PatternValidationError(errors, source_path)

    parsed_like = {
        "facets": facets_ok,
        "automation": automation,
        "required_capabilities": capabilities,
        "signals": signals,
        "predicate": predicate,
        "nodes": nodes,
        "edges": edges,
        "relationships": relationships,
    }
    spec_hash = compute_spec_hash(parsed_like)
    content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()

    return ParsedPattern(
        pattern_id=pattern_id,
        version=version,
        name=name,
        status=status,
        maturity=maturity,
        automation=automation,
        facets=facets_ok,
        aliases=aliases,
        tags=tags,
        required_capabilities=capabilities,
        signals=signals,
        predicate=predicate,
        nodes=nodes,
        edges=edges,
        relationships=relationships,
        provenance=provenance,
        review_after=review_after,
        summary=_summary_from_body(body),
        body=body,
        schema_version=schema_version,
        spec_hash=spec_hash,
        content_hash=content_hash,
        source_path=source_path,
        warnings=warnings,
    )


def validate_corpus(parsed: list[ParsedPattern]) -> list[str]:
    """Cross-note checks: duplicate IDs, broken relationship references, and
    illegal cycles in the depends_on/specializes DAG. Returns a list of errors."""
    errors: list[str] = []
    by_id: dict[str, ParsedPattern] = {}
    for pattern in parsed:
        if pattern.pattern_id in by_id:
            errors.append(
                f"duplicate pattern_id {pattern.pattern_id} "
                f"({by_id[pattern.pattern_id].source_path} and {pattern.source_path})"
            )
        else:
            by_id[pattern.pattern_id] = pattern

    known = set(by_id)
    for pattern in parsed:
        for relation, targets in pattern.relationships.items():
            for target in targets:
                if target not in known:
                    errors.append(
                        f"{pattern.pattern_id} {relation} unknown pattern {target}"
                    )

    for relation in ACYCLIC_RELATIONS:
        adjacency = {
            p.pattern_id: [t for t in p.relationships.get(relation, []) if t in known]
            for p in parsed
        }
        cycle = _find_cycle(adjacency)
        if cycle:
            errors.append(f"illegal {relation} cycle: {' -> '.join(cycle)}")
    return errors


def _find_cycle(adjacency: dict[str, list[str]]):
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {node: WHITE for node in adjacency}
    stack: list[str] = []

    def visit(node):
        color[node] = GRAY
        stack.append(node)
        for nxt in adjacency.get(node, []):
            if color.get(nxt, BLACK) == GRAY:
                return stack[stack.index(nxt):] + [nxt]
            if color.get(nxt, BLACK) == WHITE:
                found = visit(nxt)
                if found:
                    return found
        color[node] = BLACK
        stack.pop()
        return None

    for node in adjacency:
        if color[node] == WHITE:
            found = visit(node)
            if found:
                return found
    return None
