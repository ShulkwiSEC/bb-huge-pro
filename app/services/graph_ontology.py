"""Hunt-graph ontology: node classes, the predicate registry, and edge-validation helpers.

Pure Python (no Flask, no DB) so it imports and tests fast. `recon_graph._Graph.edge` is the
single choke point that calls into this module, so every edge any adapter, rule or human
writes is checked against the same typed schema.

Why a registry: the old graph said "A is related to B" (contains, mentions_host...). A real
knowledge graph states typed, directional, property-carrying facts, e.g.
`endpoint -LEAKS_FIELD_FROM_INPUT{input: username, leaks: uuid}-> data_field`. The registry is
the contract: each predicate declares its domain/range (which node kinds or classes it may join),
its properties (and which are required), its family, and a sentence template.

Casing: new typed predicates are UPPER_SNAKE; the legacy wiki predicates keep their lower_snake
names so existing refs, rows and review ids stay valid. `canonical_predicate` resolves either.

`python -m app.services.graph_ontology` prints the registry as a markdown table (the docs are
generated from it, so docs and code cannot drift).
"""

from __future__ import annotations

import hashlib
import math
import re
from datetime import datetime, timezone

# ── node kinds -> classes ────────────────────────────────────────────────────
# A predicate's domain/range may name a kind, a class, or "*". Kinds missing from this table
# (ReconEntry categories such as "technology") get class "other", which only "*" accepts.
KIND_CLASS: dict[str, str] = {
    "host": "host", "asset": "host",
    "endpoint": "endpoint",
    "data_field": "data_field",
    "technique": "technique",
    "outcome": "outcome",
    "hypothesis": "claim", "finding": "claim",
    "identity": "identity", "auth_session": "identity",
    "artifact": "evidence", "webhook_callback": "evidence", "observation": "evidence",
    "webhook": "webhook",
    "next_action": "action",
    "cve": "signal", "takeover": "signal", "vuln": "signal", "secret": "signal", "port": "signal",
    "tech": "signal", "ip": "signal", "js_bundle": "signal", "parameter": "signal",
    "recon_record": "provenance", "source_artifact": "provenance", "collection": "provenance",
    "recon_entry": "provenance", "pipeline_job": "provenance", "pipeline_artifact": "provenance",
    "program": "meta", "learning_event": "meta", "actor": "meta", "knowledge_source": "meta",
    "knowledge_concept": "meta", "knowledge_document": "provenance",
    "relationship": "meta",
}

# Names that say nothing; registering one (even as an x_ extension) would rebuild the wiki graph.
BANNED_PREDICATES = frozenset({"related_to", "mentions", "linked_to", "associated_with", "has", "is"})

# Edge families. structural/provenance edges are navigation or bookkeeping, not claims about the target.
NON_SEMANTIC_FAMILIES = frozenset({"structural", "provenance"})

# Derivation -> (default confidence, hard cap). `human` is reserved for the learning-event path;
# `inferred` can only exceed 0.70 through an explicit human confirmation (floors at 0.95).
DERIVATION_CONFIDENCE: dict[str, tuple[float, float]] = {
    "structural": (1.0, 1.0), "observed": (0.8, 0.95), "inferred": (0.5, 0.70), "human": (0.95, 1.0),
}
QUARANTINE_CAP = 0.30  # confidence ceiling for an edge that violates the schema
MERGE_RANK = {"structural": 0, "inferred": 1, "observed": 2, "human": 3}


def _p(family, domain, range_, props=(), required=(), multi=None, derivation="observed",
       cap=None, temporal=False, symmetric=False, lineage=None, template=None):
    """Build one registry entry with defaults applied.

    `lineage` defaults to True except for chain/topology families (they are directional facts, not
    navigation: walking them as "parents" would create misleading shortcuts to the root).
    `props` is a {name: description} mapping or a bare list of names.
    """
    props = dict(props) if isinstance(props, dict) else {n: "" for n in props}
    return {
        "family": family, "domain": frozenset(domain), "range": frozenset(range_), "props": props,
        "required": tuple(required), "multi": dict(multi or {}), "derivation": derivation,
        "cap": cap, "temporal": temporal, "symmetric": symmetric,
        "lineage": (family not in ("chain", "topology")) if lineage is None else lineage,
        "template": template,
    }


_ANY = ("*",)
PREDICATES: dict[str, dict] = {
    # ── structural (non-semantic): membership/navigation ────────────────────
    "contains": _p("structural", _ANY, _ANY, derivation="structural"),
    "organizes": _p("structural", ("collection",), _ANY, derivation="structural"),
    "source_node": _p("structural", ("relationship",), _ANY, derivation="structural"),
    "target_node": _p("structural", ("relationship",), _ANY, derivation="structural"),
    # ── provenance (non-semantic): where a node/claim came from ─────────────
    "supports": _p("provenance", ("source_artifact",), _ANY),
    "produced": _p("provenance", ("pipeline_job",), _ANY),
    "generated": _p("provenance", ("pipeline_job",), ("pipeline_artifact",)),
    "mentions_host": _p("provenance", ("recon_record",), ("host",), derivation="inferred"),
    "documents_host": _p("provenance", ("recon_record",), ("host",)),
    "url_host": _p("provenance", ("recon_record",), ("host",)),
    "performed": _p("provenance", ("actor",), ("learning_event",)),
    "about": _p("provenance", ("learning_event",), _ANY),
    "cites": _p("provenance", ("learning_event",), _ANY),
    "recalled": _p("provenance", ("learning_event",), ("knowledge_source",)),
    "reviews": _p("provenance", ("learning_event",), ("relationship",)),
    # ── approved shared knowledge (virtual: resolved at read time from the published corpus, never stored) ──
    "REFERENCES_CONCEPT": _p("knowledge", ("tech", "finding", "cve", "vuln"), ("knowledge_concept",), derivation="inferred", lineage=False,
                             props={"basis": "technology-name | cwe"}),
    "SUGGESTS_TESTING": _p("knowledge", ("endpoint", "data_field"), ("knowledge_concept",), derivation="inferred", lineage=False,
                           props={"basis": "parameter-name:<tag>", "param": "parameter name"}),
    "CLASSIFIED_AS": _p("knowledge", ("knowledge_concept",), ("knowledge_concept",), derivation="human", lineage=False,
                        props={"kind": "relation kind from the reviewed taxonomy"}),
    "DOCUMENTED_BY": _p("knowledge", ("knowledge_concept",), ("knowledge_document",), derivation="structural", lineage=False),
    # ── legacy facts (semantic) ──────────────────────────────────────────────
    "resolves_to": _p("fact", ("host",), ("ip",)),
    "cname_to": _p("fact", ("host",), ("host",)),
    "runs": _p("fact", ("host", "asset"), ("tech",)),
    "exposes": _p("fact", ("host",), ("port",)),
    "takeover_candidate": _p("fact", ("host",), ("takeover",), derivation="inferred"),
    "has_lead": _p("fact", ("host",), ("vuln",)),
    "serves": _p("fact", ("host", "asset"), ("endpoint",)),
    "hosts": _p("fact", ("host",), ("js_bundle",)),
    "leaks": _p("fact", ("js_bundle",), ("secret",)),
    "references": _p("fact", ("js_bundle", "observation"), ("endpoint", "cve")),
    "identifies": _p("fact", ("recon_entry",), _ANY),
    "recommends": _p("fact", _ANY, ("next_action",), derivation="inferred"),
    "records_action": _p("fact", ("learning_event",), ("next_action",)),
    # has_observation / targeted_by / affected_by accept `program` because the root is the
    # fallback parent when no host/endpoint/asset is known (recon_graph._ingest_db).
    "has_observation": _p("fact", ("host", "program"), ("observation",)),
    "affected_by": _p("fact", ("host", "asset", "endpoint", "program"), ("cve", "finding"), derivation="inferred"),
    # ── legacy epistemic (semantic): hypothesis/finding/evidence lifecycle ──
    "suggests": _p("epistemic", ("observation",), ("hypothesis",)),
    "targeted_by": _p("epistemic", ("endpoint", "asset", "host", "program"), ("hypothesis",)),
    "confirmed_by": _p("epistemic", ("hypothesis",), ("finding",)),
    "supported_by": _p("epistemic", ("finding", "hypothesis", "observation"), ("artifact",)),
    "has_session": _p("epistemic", ("identity",), ("auth_session",)),
    "uses_webhook": _p("epistemic", ("finding",), ("webhook",)),
    "received": _p("epistemic", ("webhook",), ("webhook_callback",)),
    # ── new typed data-flow predicates ───────────────────────────────────────
    "ACCEPTS_PARAM": _p(
        "dataflow", ("endpoint",), ("data_field",), temporal=True,
        props={"param": "parameter name as sent", "location": "query | body | form | path",
               "authenticated": "request carried credentials"},
        required=("param", "location"), template="{s} accepts {param} in {location}"),
    "RETURNS_FIELD": _p(
        "dataflow", ("endpoint",), ("data_field",), temporal=True,
        props={"field": "response field name", "path": "JSON path, e.g. $.uuid", "status": "HTTP status",
               "shape": "uuid | email | jwt | numeric | hex | string"},
        required=("field", "path"), template="{s} returns {field} at {path}"),
    "REQUIRES_PARAM": _p(
        "dataflow", ("endpoint",), ("data_field",), derivation="inferred", temporal=True,
        props={"param": "parameter the endpoint needs",
               "basis": "identifier_in_action_request | hypothesis_attack_path | human"},
        required=("param", "basis"), template="{s} requires {param}"),
    "LEAKS_FIELD_FROM_INPUT": _p(
        "dataflow", ("endpoint",), ("data_field",), temporal=True,
        props={"input": "request input that selects the record (first sorted)",
               "inputs": "all inputs when more than one", "leaks": "identifier returned",
               "response_path": "JSON path of the leaked field", "shape": "value shape label",
               "status": "HTTP status", "auth": "none | credentialed"},
        required=("input", "leaks"), multi={"input": "inputs"},
        template="{s} leaks {leaks} from input {input}"),
    "SATISFIES_REQUIRED_PARAM": _p(
        "dataflow", ("data_field",), ("endpoint",), derivation="inferred", cap=0.70, temporal=True,
        lineage=False,
        props={"target": "METHOD host/path of the endpoint that needs the field",
               "target_param": "parameter it satisfies", "impact": "what the leak bypasses",
               "via_endpoints": "endpoints that leak the field (cap 5)"},
        required=("target", "target_param", "impact"),
        template="{s} satisfies required param {target_param} of {target} ({impact})"),
    # ── chain predicates ─────────────────────────────────────────────────────
    "ENABLES_CROSS_HOST_CHAIN": _p(
        "chain", ("endpoint",), ("endpoint",), derivation="inferred", temporal=True,
        props={"from_host": "host of the leaking endpoint", "to_host": "host of the consuming endpoint",
               "via_field": "data field carried across", "impact": "what the hop bypasses"},
        required=("from_host", "to_host", "via_field"),
        template="{s} enables {o} across hosts {from_host} -> {to_host} via {via_field}"),
    "ENABLES_CHAIN_STEP": _p(
        "chain", ("endpoint",), ("endpoint",), derivation="inferred", temporal=True,
        props={"host": "shared host", "via_field": "data field carried", "impact": "what the hop bypasses"},
        required=("host", "via_field"), template="{s} enables {o} on {host} via {via_field}"),
    "COMPLETES_ATTACK_CHAIN": _p(
        "chain", ("endpoint",), ("outcome",), derivation="inferred", temporal=True,
        props={"technique": "technique slug", "outcome": "outcome label", "via_field": "field the chain used",
               "basis": "hypothesis | technique_default"},
        required=("technique", "outcome"),
        template="{s} completes attack chain ({technique}) -> {outcome}"),
    # ── epistemic typed predicates ───────────────────────────────────────────
    "USES_TECHNIQUE": _p(
        "epistemic", ("hypothesis", "finding", "endpoint"), ("technique",), temporal=True,
        props={"basis": "cwe | weakness_hint | chain_table"}, required=("basis",),
        template="{s} uses technique {o}"),
    "HAS_IMPACT": _p(
        "epistemic", ("hypothesis", "finding"), ("outcome",), temporal=True,
        props={"basis": "impact_hypothesis | via_hypothesis"}, required=("basis",),
        template="{s} has impact {o}"),
    "IMPLEMENTS_WEAKNESS": _p(
        "epistemic", ("technique",), ("technique",), derivation="inferred", temporal=True, lineage=False,
        props={"basis": "chain_table"},
        template="{s} implements weakness {o}"),
    "RAISES_HYPOTHESIS": _p(
        "epistemic", ("cve",), ("hypothesis",), derivation="inferred", temporal=True,
        props={"basis": "cve_id_in_text"}, template="{s} raised hypothesis {o}"),
    # ── topology ─────────────────────────────────────────────────────────────
    "BACKS": _p(
        "topology", ("host",), ("host",), derivation="inferred", temporal=True,
        props={"role": "api_backend | data_supplier", "via_fields": "fields that flow", "endpoints": "count"},
        required=("role",), template="{s} is the {role} for {o}"),
    "SHARES_MECHANISM_WITH": _p(
        "topology", ("host",), ("host",), derivation="inferred", temporal=True, symmetric=True,
        props={"field": "shared identifier field", "mechanism": "e.g. user-uuid"},
        required=("field",), template="{s} and {o} share the {mechanism} mechanism"),
    # ── evidence / identity facts ────────────────────────────────────────────
    "EVIDENCES": _p(
        "fact", ("artifact", "webhook_callback"), ("endpoint", "finding"), temporal=True,
        props={"kind": "http_pair | oob_callback", "status": "HTTP status", "occurred_at": "source timestamp"},
        required=("kind",), template="{s} is {kind} evidence for {o}"),
    "EXERCISED": _p(
        "fact", ("identity",), ("endpoint",), temporal=True,
        props={"via": "http_pair | coverage", "vulnerability_class": "class tested",
               "vulnerability_classes": "all classes tested", "status": "coverage status"},
        required=("via",), multi={"vulnerability_class": "vulnerability_classes"},
        template="{s} exercised {o}"),
    "AUTHENTICATES_TO": _p(
        "fact", ("identity",), ("host",), temporal=True,
        props={"basis": "login_url | session_base_url"}, required=("basis",),
        template="{s} authenticates to {o}"),
    "CHAINS_WITH": _p(
        "fact", ("finding",), ("finding",), temporal=True, symmetric=True,
        props={"basis": "why the findings chain"}, template="{s} chains with {o}"),
    # A recon signal (parameter, credential, unclassified entry) tied to the host/endpoint its own notes or
    # source name. Not lineage: it is a fact about the target, never a parent->child navigation edge.
    "OBSERVED_ON": _p(
        "fact", _ANY, ("host", "endpoint"), derivation="inferred", lineage=False,
        template="{s} observed on {o}"),
    "ORIGINATED_FROM": _p(
        "fact", ("webhook_callback",), ("ip",), temporal=True,
        template="callback {s} came from {o}"),
}

# Names shipped with the code; x_ extensions are the only ones register_predicate may add or replace.
_CORE_PREDICATES = frozenset(PREDICATES)
_EXT_NAME = re.compile(r"^x_[a-z][a-z0-9_]{2,37}$")


def canonical_predicate(name) -> str | None:
    """Resolve any casing of a registered predicate to its stored name, else None.

    Why: UPPER_SNAKE typed predicates and lower_snake legacy ones coexist, so callers (routes, MCP,
    humans) must not need to know which. Tries exact, then upper, then lower. Unregistered or
    banned/vague names ("related_to") return None, which the caller treats as a schema violation.
    """
    name = str(name or "").strip()
    for candidate in (name, name.upper(), name.lower()):
        if candidate in PREDICATES:
            return candidate
    return None


def _kind_class(kind: str) -> str:
    """Class of a node kind; unknown kinds are "other" (accepted only by a "*" domain/range)."""
    return KIND_CLASS.get(kind, "other")


def _kind_ok(kind: str, allowed) -> bool:
    """True when `kind` matches a domain/range set by wildcard, exact kind, or class."""
    return "*" in allowed or kind in allowed or _kind_class(kind) in allowed


def validate_edge(rel: str, src_kind: str, dst_kind: str, props: dict | None) -> list[str]:
    """Return schema violations for one edge; an empty list means valid.

    Reasons: `unregistered_predicate`, `domain:<kind>`, `range:<kind>`, `missing_prop:<name>`
    (in that order). A required prop that has a `multi` list twin (input -> inputs) is satisfied
    by either. Prop *values* are not validated here, only presence; redaction is the caller's job.
    Edge case: an unregistered predicate short-circuits, since it has no domain/range to check.
    """
    name = canonical_predicate(rel)
    if name is None:
        return ["unregistered_predicate"]
    spec, props, out = PREDICATES[name], props or {}, []
    if not _kind_ok(src_kind, spec["domain"]):
        out.append(f"domain:{src_kind}")
    if not _kind_ok(dst_kind, spec["range"]):
        out.append(f"range:{dst_kind}")
    for prop in spec["required"]:
        twin = spec["multi"].get(prop)
        if props.get(prop) in (None, "", [], {}) and not (twin and props.get(twin)):
            out.append(f"missing_prop:{prop}")
    return out


class _Missing(dict):
    """format_map helper: an absent prop renders as '?' instead of raising KeyError."""

    def __missing__(self, key):
        """Called by str.format_map for an unknown key: render "?" so one absent prop never breaks a listing."""
        return "?"


def render_fact(rel: str, src_ref: str, dst_ref: str, props: dict | None = None) -> str:
    """One-sentence rendering of an edge, computed at read time so it is never stale.

    `{s}`/`{o}` are the refs with their kind prefix removed (`endpoint:GET h/p` -> `GET h/p`),
    which is the node display name for every kind that matters here. A multi-valued `input` shows
    all inputs. Legacy predicates without a template render as `src predicate dst`.
    Edge case: a missing prop renders as "?" rather than failing the whole listing.
    """
    name = canonical_predicate(rel)
    props = dict(props or {})
    if props.get("inputs"):
        props["input"] = ", ".join(str(v) for v in props["inputs"])
    values = _Missing({k: v for k, v in props.items() if not isinstance(v, (list, dict))})
    values.update(s=src_ref.partition(":")[2] or src_ref, o=dst_ref.partition(":")[2] or dst_ref)
    template = (PREDICATES[name]["template"] if name else None) or "{s} " + str(rel).replace("_", " ") + " {o}"
    try:
        return template.format_map(values)
    except (ValueError, IndexError):
        return f"{values['s']} {rel} {values['o']}"


def edge_id(program_id, src: str, rel: str, dst: str) -> str:
    """Deterministic edge id. FROZEN: stored `relationship:<id>` review refs depend on it.

    Rules cite premise edges by id before they are inserted, so the id must be computable from the
    key alone. Changing this formula orphans every human review (a test pins it).
    """
    return "rel_" + hashlib.sha1((str(program_id) + src + rel + dst).encode()).hexdigest()[:32]


def confidence_label(score: float) -> str:
    """Legacy string label for a numeric confidence: >=0.8 high, >=0.5 medium, else low."""
    return "high" if score >= 0.8 else "medium" if score >= 0.5 else "low"


def clamp_confidence(value, derivation: str, cap: float | None = None) -> float:
    """Clamp `value` to [0, derivation cap] (and an optional per-predicate cap); None -> default.

    Why: an LLM- or regex-guessed link must never read as certain. Inferred is capped at 0.70; only
    a human confirmation (which floors at 0.95) lifts it. Non-finite/garbage input falls back to
    the derivation default instead of propagating NaN. Unknown derivations use the inferred row.
    """
    default, ceiling = DERIVATION_CONFIDENCE.get(derivation, DERIVATION_CONFIDENCE["inferred"])
    if cap is not None:
        ceiling = min(ceiling, cap)
    try:
        number = float(value)
        if not math.isfinite(number):
            raise ValueError
    except (TypeError, ValueError):
        number = default
    return round(max(0.0, min(number, ceiling)), 4)


def noisy_or(values) -> float:
    """Combine independent confidences: 1 - prod(1 - c_i). Empty input gives 0.0."""
    remaining = 1.0
    for value in values:
        remaining *= 1.0 - max(0.0, min(float(value), 1.0))
    return 1.0 - remaining


def edge_live(row, as_of: datetime | None = None, include_invalid: bool = False) -> bool:
    """Is this edge visible? `row` is any object/dict with valid_at, invalid_at, expired_at.

    Default (live): not invalidated and not expired. `as_of=T` (world time): valid by T and not
    invalidated by T. `include_invalid` shows everything (history view). Legacy rows whose columns
    are NULL are always live. Naive datetimes are treated as UTC.
    """
    if include_invalid:
        return True
    get = (lambda k: row.get(k)) if isinstance(row, dict) else (lambda k: getattr(row, k, None))
    valid_at, invalid_at, expired_at = get("valid_at"), get("invalid_at"), get("expired_at")
    if as_of is None:
        return invalid_at is None and expired_at is None
    utc = lambda d: d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d  # noqa: E731
    when = utc(as_of)
    return (valid_at is None or utc(valid_at) <= when) and (invalid_at is None or utc(invalid_at) > when)


def temporal_predicates() -> frozenset:
    """Names of registered predicates whose edges are retired (tombstoned) instead of deleted.

    Why a function and not a constant: `register_predicate` can add `x_` extensions at runtime, and
    rebuild must see them. Legacy wiki predicates are all `temporal=False` so the ~300k structural and
    provenance rows never pay tombstone bookkeeping.
    """
    return frozenset(name for name, spec in PREDICATES.items() if spec["temporal"])


def edge_usable(edge: dict) -> bool:
    """May an inference rule use this IN-MEMORY edge (`_Graph.edges` value) as a premise?

    False when a human rejected it or it was quarantined for a schema violation: both mean "do not
    build conclusions on this". A rejected edge is kept and flagged on every rebuild (deterministic
    ids), so a rule that forgets this check would resurrect a fact a human already killed.
    """
    details = edge.get("details") or {}
    return details.get("review_status") != "rejected_by_human" and not details.get("schema_violation")


def is_semantic(rel: str) -> bool:
    """True when the predicate states a claim about the target (not structural/provenance).

    Unregistered names are not semantic: a quarantined edge must never count as linkage.
    """
    name = canonical_predicate(rel)
    return bool(name) and PREDICATES[name]["family"] not in NON_SEMANTIC_FAMILIES


def is_lineage(rel: str) -> bool:
    """True when the edge may be walked as parent -> child navigation (root lineage).

    Unregistered names default to True so legacy/unknown rows keep today's behaviour.
    """
    name = canonical_predicate(rel)
    return True if name is None else PREDICATES[name]["lineage"]


def register_predicate(name: str, *, domain, range, family: str = "fact", props=None, required=(),
                       derivation: str = "inferred", temporal: bool = True, template: str | None = None,
                       multi=None, symmetric: bool = False, lineage: bool | None = None) -> dict:
    """Register an extension predicate (`x_<ns>_<name>`) so later sources plug in the same way.

    Raises ValueError for: a name that is not `x_` + lowercase (<= 40 chars), a collision with a
    core name, a banned vague name, a missing domain/range, or an unknown family/derivation.
    Re-registering the same x_ name replaces it (idempotent for adapters loaded twice).
    Adapter authors must not name props with secret-ish words (pass/token/secret/cookie/session/
    email/phone/body/payload/value): the core redactor strips such prop keys.
    """
    if name in _CORE_PREDICATES or name in BANNED_PREDICATES:
        raise ValueError(f"{name!r} is a core or banned predicate and cannot be re-registered")
    if not _EXT_NAME.match(name):
        raise ValueError(f"extension predicates must match {_EXT_NAME.pattern} (got {name!r})")
    if not domain or not range:
        raise ValueError("domain and range are mandatory (kinds, classes or '*')")
    if family not in {"structural", "provenance", "fact", "epistemic", "dataflow", "chain", "topology"}:
        raise ValueError(f"unknown family {family!r}")
    if derivation not in DERIVATION_CONFIDENCE:
        raise ValueError(f"unknown derivation {derivation!r}")
    entry = _p(family, domain, range, props=props or (), required=required, multi=multi,
               derivation=derivation, temporal=temporal, symmetric=symmetric, lineage=lineage,
               template=template)
    PREDICATES[name] = entry
    return entry


def register_kind(kind: str, klass: str) -> None:
    """Register an extension node kind (`x_<ns>_<name>`) under an existing class.

    Why a class is required: domain/range checks and the linkage queue work on classes, so an
    extension kind must slot into one the core already understands. Raises ValueError otherwise.
    """
    if not _EXT_NAME.match(kind):
        raise ValueError(f"extension kinds must match {_EXT_NAME.pattern} (got {kind!r})")
    if klass not in set(KIND_CLASS.values()):
        raise ValueError(f"unknown class {klass!r}; use one of {sorted(set(KIND_CLASS.values()))}")
    KIND_CLASS[kind] = klass


# ── data fields (entity resolution for parameters / response fields) ──────────
# A data_field node is a NAME-level entity ("uuid", "username"), never a value. Two spellings of the same
# thing collapse to one node ONLY through an alias table or a user-domain prefix; anything that merely
# looks similar (`order_uuid`) keeps its own key so unrelated identifiers are never falsely joined.
FIELD_ALIAS_GROUPS: dict[str, tuple[str, ...]] = {
    "uuid": ("uuid", "guid"),
    "user_id": ("user_id", "userid", "uid", "usr_id", "member_id", "customer_id", "profile_id"),
    "account_id": ("account_id", "acct_id", "org_id", "tenant_id"),
    "email": ("email", "e_mail", "email_address", "mail"),
    "username": ("username", "user_name", "login", "handle", "screen_name", "nickname"),
    "phone": ("phone", "mobile", "msisdn", "phone_number", "mobile_number"),
    "token": ("token",),
}
# Normalised full name -> class. A hit returns key == class (every spelling collapses to ONE node).
FIELD_ALIASES: dict[str, str] = {name: cls for cls, names in FIELD_ALIAS_GROUPS.items() for name in names}
# Ordered fallbacks for names that are not aliases: the class is known but the KEY stays the full
# normalised name, so `order_uuid` is a class-uuid field that joins only to another `order_uuid`.
# Every identifier pattern is ANCHORED at the end of the name: an unanchored `phone|mobile` classified
# `mobile_app_version` as a phone and `email_template` as an email (false LEAKS facts), and put
# data-bearing dynamic keys (`msisdn_447700900123`) into node keys.
FIELD_REGEX: tuple[tuple[re.Pattern, str], ...] = tuple((re.compile(p), c) for p, c in (
    (r"(^|_)(uuid|guid)$", "uuid"),
    (r"(^|_)e_?mail(_address)?$", "email"),
    (r"(^|_)(phone|mobile|msisdn)(_number|_no|_num)?$", "phone"),
    (r"(^|_)token$", "token"),
    (r"^(otp|code|pin|passcode)$", "token"),
    (r"^[a-z0-9]+_id$", "object_id"),
))
_USER_DOMAIN_PREFIX = re.compile(r"^(?:user|account|profile|member|customer)_(.+)$")
_DIGIT_RUN = re.compile(r"\d{6,}")  # a name holding a 6+ digit run is a VALUE used as a key (a phone, an account number)
_FIELD_NAME_OK = re.compile(r"^[A-Za-z0-9_.\[\] -]{1,64}$")

# Identifier classes the chain rules join on. Defined here (not in graph_infer) because the HTTP-pair
# adapter needs them to decide what counts as a leak; graph_infer imports them.
LEAK_CLASSES = frozenset({"uuid", "user_id", "account_id", "email", "phone", "token"})
INPUT_CLASSES = frozenset({"username", "email", "phone", "user_id", "account_id", "uuid"})


def field_key(name) -> tuple[str, str | None]:
    """Resolve a raw parameter/field name to `(node_key, semantic_class | None)`; class None = no node.

    Steps: normalise (camelCase / kebab / spaces -> lower snake) -> full-name alias -> strip ONE
    user-domain prefix (user_/account_/profile_/member_/customer_) and retry the alias -> class
    regexes (key stays the full normalised name) -> `(name, None)`.
    So `userUuid`, `user_uuid`, `uuid`, `GUID` all give `("uuid","uuid")`, `order_uuid` gives
    `("order_uuid","uuid")` (NOT merged), `code` gives `("code","token")`, `order_id` gives
    `("order_id","object_id")`, and `id`, `page`, `q`, `display_name`, `new_password` give class None.
    Edge cases: non-strings, empty names, names over 64 chars, or characters outside letters/digits/
    `_ . [ ] - space` (e.g. a pasted `uuid=abc` value) return class None, so a value can never become
    a node key. A name containing a run of 6+ digits (`msisdn_447700900123`, `phone_5551234567`) is a
    value used as a key (dynamic maps keyed by phone/account number) and also returns class None; the
    class regexes are end-anchored so `mobile_app_version` / `email_template` stay unclassified.
    Pure and deterministic; the same input always yields the same key.
    """
    if not isinstance(name, str) or not _FIELD_NAME_OK.match(name.strip()):
        return (str(name or "")[:64].strip().lower(), None)
    text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name.strip())
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", text)
    norm = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if not norm:
        return ("", None)
    if _DIGIT_RUN.search(norm):
        return (norm, None)
    if norm in FIELD_ALIASES:
        return (FIELD_ALIASES[norm], FIELD_ALIASES[norm])
    stripped = _USER_DOMAIN_PREFIX.match(norm)
    if stripped and stripped.group(1) in FIELD_ALIASES:
        cls = FIELD_ALIASES[stripped.group(1)]
        return (cls, cls)
    for pattern, cls in FIELD_REGEX:
        if pattern.search(norm):
            return (norm, cls)
    return (norm, None)


_SHAPE_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_SHAPE_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SHAPE_JWT = re.compile(r"^eyJ[\w-]+\.[\w-]+\.[\w-]*$")
_SHAPE_NUM = re.compile(r"^-?\d+(\.\d+)?$")
_SHAPE_HEX = re.compile(r"^[0-9a-f]{16,}$", re.I)


def token_like(value) -> bool:
    """Does a leaf VALUE look like a secret/OTP rather than an envelope word (`OK`, `done`, `200`)?

    Why: the `token` field class includes the bare names `code`/`otp`/`pin`, but `{"code": "OK"}` is a
    status envelope, and joining it to an OTP parameter on another host fabricates a cross-host chain.
    A value is token-like when it is a jwt/hex/uuid shape, a number of 4+ digits (an OTP leak; `{"code":
    200}` is below that), or a whitespace-free string of 8+ chars containing a digit. Plain words never
    are. Only the shape decides; the value is not stored. Edge: bool/None/empty are not token-like.
    """
    if isinstance(value, bool) or value is None:
        return False
    text = str(value).strip()
    shape = value_shape(value)
    if shape in ("jwt", "hex", "uuid"):
        return True
    if shape == "numeric":
        return len(re.sub(r"\D", "", text)) >= 4
    return bool(len(text) >= 8 and not re.search(r"\s", text) and re.search(r"\d", text))


def value_shape(value) -> str:
    """Label the SHAPE of a scalar value (uuid | email | jwt | numeric | hex | string), never the value.

    Why: a graph fact "returns a uuid" is useful, the uuid itself is a secret-adjacent identifier we
    must not store. The caller keeps only this label. Booleans and None are "string" (callers skip
    them earlier); a numeric-looking string and a real number are both "numeric".
    """
    if isinstance(value, bool) or value is None:
        return "string"
    if isinstance(value, (int, float)):
        return "numeric"
    text = str(value).strip()
    if _SHAPE_UUID.match(text):
        return "uuid"
    if _SHAPE_EMAIL.match(text):
        return "email"
    if _SHAPE_JWT.match(text):
        return "jwt"
    if _SHAPE_NUM.match(text):
        return "numeric"
    if _SHAPE_HEX.match(text):
        return "hex"
    return "string"


# ── outcomes ─────────────────────────────────────────────────────────────────
# First regex match wins: (pattern, canonical label, severity 1-10). The label's slug is the outcome
# node key, so a hypothesis' HAS_IMPACT edge and a later COMPLETES_ATTACK_CHAIN edge land on one node.
OUTCOMES: tuple[tuple[re.Pattern, str, int], ...] = tuple(
    (re.compile(pattern, re.I | re.S), label, severity) for pattern, label, severity in (
        (r"0[- ]?click.*(\bato\b|account[- ]takeover)|(\bato\b|account[- ]takeover).*0[- ]?click", "0-Click ATO", 10),
        (r"account[- ]takeover|\bato\b", "Account Takeover", 9),
        (r"remote code|\brce\b", "Remote Code Execution", 10),
        (r"privilege escalation", "Privilege Escalation", 8),
        (r"\bidor\b|object[- ]level", "Unauthorized Data Access (IDOR)", 7),
        (r"\bpii\b|personal data|data (leak|exposure)", "Sensitive Data Exposure", 7),
    ))
UNKNOWN_OUTCOME_SEVERITY = 5


def slug(value, sep: str = "-", limit: int = 60) -> str:
    """Lowercase `value` with every run of non-alphanumerics collapsed to `sep` (default "-"), trimmed to `limit`.

    Why: stable node keys from free text (outcome labels, weakness hints). Returns "" when nothing
    alphanumeric is left, so callers can skip symbol-only input instead of creating a nameless node.
    """
    return re.sub(r"[^a-z0-9]+", sep, str(value or "").lower()).strip(sep)[:limit].strip(sep)


def outcome_for(text) -> tuple[str, str, int] | None:
    """Map free impact text to `(node_key, label, severity)`; None for empty/symbol-only text.

    A known pattern gives its canonical label ("0-Click ATO via username lookup" -> `0-click-ato`).
    Unknown text becomes a NON-canonical outcome whose label is the text itself (<= 80 chars) at
    severity 5, so nothing a hunter wrote is dropped but nothing is mistaken for a canonical impact.
    Edge case: the key is the slug of the label, so two spellings of one canonical impact merge.
    """
    text = " ".join(str(text or "").split())
    if not text:
        return None
    for pattern, label, severity in OUTCOMES:
        if pattern.search(text):
            return slug(label), label, severity
    key = slug(text)
    return (key, text[:80], UNKNOWN_OUTCOME_SEVERITY) if key else None


# ── attack techniques and impact (seed tables for the chain rules) ───────────────
# Why a table: a chain's technique and default outcome come from the SHAPE of the last hop (what kind
# of identifier flows into what kind of action). It is a seed, shaped so a later adapter (the
# `.opencode/rules/chain-table.md` reader) can replace or extend rows through the same structure.
# First matching row wins; `path_re=None` matches any path. `classes` are field_key classes.
TECHNIQUES: tuple[dict, ...] = (
    {"id": "recovery_identifier_abuse", "label": "Recovery identifier abuse", "cwe": "640",
     "path_re": re.compile(r"(recover|reset|forgot|confirm|verify)", re.I),
     "classes": frozenset({"uuid", "user_id", "account_id", "email"}), "outcome": "Account Takeover"},
    {"id": "idor_id_chaining", "label": "IDOR via chained identifier", "cwe": "639", "path_re": None,
     "classes": frozenset({"uuid", "user_id", "account_id", "object_id"}),
     "outcome": "Unauthorized Data Access (IDOR)"},
    {"id": "token_chaining", "label": "Token chaining", "cwe": None, "path_re": None,
     "classes": frozenset({"token"}), "outcome": "Authentication Bypass"},
)

# What a leaked identifier of this class bypasses once it satisfies a required parameter.
IMPACT: dict[str, str] = {
    "uuid": "bypasses_guessability", "user_id": "bypasses_guessability",
    "account_id": "bypasses_ownership_check", "email": "bypasses_ownership_check",
    "phone": "bypasses_ownership_check", "token": "bypasses_authentication",
}


def technique_for(path: str, field_class: str | None) -> dict | None:
    """First TECHNIQUES row whose path regex and field class both match, else None.

    `path` is the endpoint path (no host); `field_class` is the via_field's semantic class. Edge
    cases: a None class never matches (an unclassified field is not evidence of any technique); a
    row with `path_re=None` ignores the path, so order matters (the recovery row is tried first).
    """
    for row in TECHNIQUES:
        if field_class in row["classes"] and (row["path_re"] is None or row["path_re"].search(path or "")):
            return row
    return None


# ── linkage hints ────────────────────────────────────────────────────────────
# Kinds that are bookkeeping, not entities a hunter reasons about: they never need semantic links, so
# the unlinked-node queue hides them unless include_provenance is set (96k recon_records would drown it).
LINKAGE_EXEMPT_KINDS = frozenset(k for k, c in KIND_CLASS.items() if c in ("provenance", "meta"))

# What a hunter should look for to connect an unlinked node of this kind (shown as `expected`).
EXPECTED_LINKS: dict[str, tuple[str, ...]] = {
    "identity": ("AUTHENTICATES_TO", "EXERCISED", "has_session"),
    "auth_session": ("has_session",),
    "hypothesis": ("targeted_by", "suggests", "USES_TECHNIQUE", "HAS_IMPACT"),
    "finding": ("confirmed_by", "affected_by", "HAS_IMPACT"),
    "observation": ("has_observation", "suggests"),
    "artifact": ("supported_by", "EVIDENCES"),
    "webhook": ("uses_webhook", "received"),
    "webhook_callback": ("received", "EVIDENCES", "ORIGINATED_FROM"),
    "next_action": ("recommends", "records_action"),
    "data_field": ("ACCEPTS_PARAM", "RETURNS_FIELD"),
    "endpoint": ("serves", "ACCEPTS_PARAM", "RETURNS_FIELD", "EVIDENCES", "EXERCISED"),
    "technique": ("USES_TECHNIQUE", "COMPLETES_ATTACK_CHAIN"),
    "outcome": ("HAS_IMPACT", "COMPLETES_ATTACK_CHAIN"),
}
for _kind in ("cve", "takeover", "vuln", "secret", "port"):
    EXPECTED_LINKS[_kind] = ("affected_by", "takeover_candidate", "has_lead", "leaks", "exposes", "RAISES_HYPOTHESIS")


def expected_links(kind: str) -> list[str]:
    """Predicates that would connect a node of `kind` (empty for kinds with no hint)."""
    return list(EXPECTED_LINKS.get(kind, ()))


def ontology_dict() -> dict:
    """The whole registry as plain JSON: what `GET /graph/ontology` and `bb_graph_query mode=ontology` return.

    Why: an agent that must write a typed edge (or read one) needs the vocabulary: which predicates
    exist, which node kinds each may join (domain/range), which props are required, and how an edge
    renders as a sentence. Everything is converted to JSON types (sets -> sorted lists) and sorted so
    the output is deterministic and diff-able. Extension predicates registered at runtime appear too.
    Returns `{predicates, kinds, field_classes, outcomes, techniques}`; `kinds` maps kind -> class,
    `field_classes` maps a class to its alias names and regex fallbacks (key collapse rules).
    """
    predicates = [{"name": name, "family": spec["family"], "domain": sorted(spec["domain"]),
                   "range": sorted(spec["range"]), "props": dict(spec["props"]), "required": list(spec["required"]),
                   "multi": dict(spec["multi"]), "derivation": spec["derivation"], "cap": spec["cap"],
                   "temporal": spec["temporal"], "symmetric": spec["symmetric"], "lineage": spec["lineage"],
                   "template": spec["template"]} for name, spec in sorted(PREDICATES.items())]
    field_classes = {cls: {"aliases": list(names), "regex": []} for cls, names in FIELD_ALIAS_GROUPS.items()}
    for pattern, cls in FIELD_REGEX:
        field_classes.setdefault(cls, {"aliases": [], "regex": []})["regex"].append(pattern.pattern)
    return {"predicates": predicates, "kinds": dict(sorted(KIND_CLASS.items())), "field_classes": field_classes,
            "outcomes": [{"label": label, "severity": severity, "pattern": pattern.pattern} for pattern, label, severity in OUTCOMES],
            "techniques": [{"id": t["id"], "label": t["label"], "cwe": t["cwe"], "classes": sorted(t["classes"]),
                            "outcome": t["outcome"], "path_re": t["path_re"].pattern if t["path_re"] else None}
                           for t in TECHNIQUES]}


def registered_names() -> list[str]:
    """Sorted predicate names, for error messages that let a caller fix its call in one retry."""
    return sorted(PREDICATES)


def markdown_table() -> str:
    """Render the registry as a markdown table (used by `python -m` and the generated docs)."""
    rows = ["| predicate | family | domain -> range | required props | props | derivation |", "|---|---|---|---|---|---|"]
    for name, s in PREDICATES.items():
        rows.append(f"| `{name}` | {s['family']} | {','.join(sorted(s['domain']))} -> {','.join(sorted(s['range']))} "
                    f"| {', '.join(s['required']) or '-'} | {', '.join(s['props']) or '-'} | {s['derivation']} |")
    return "\n".join(rows)


if __name__ == "__main__":
    print(markdown_table())
