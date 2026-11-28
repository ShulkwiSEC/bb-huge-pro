"""Hunt-graph chain inference: data-flow rules that turn observed facts into attack-chain edges.

What this adds on top of the observed facts (`graph_ingest`, S4): the pair adapter says "endpoint A
returned identifier F given input X" (LEAKS_FIELD_FROM_INPUT) and "endpoint B accepted F"
(ACCEPTS_PARAM). The rules here join those facts across endpoints and hosts:

    R0  requires_action_request  B -REQUIRES_PARAM-> F        (a state-changing action sends an identifier)
    R0b requires_attack_path     B -REQUIRES_PARAM-> F        (a hypothesis' attack_path says B needs F)
    R1  leak_satisfies_requirement  F -SATISFIES_REQUIRED_PARAM-> B   (some endpoint leaks what B requires)
    R2  satisfy_enables_step     A -ENABLES_CROSS_HOST_CHAIN / ENABLES_CHAIN_STEP-> B
    R3  chain_complete_outcome   B -COMPLETES_ATTACK_CHAIN-> outcome (+ USES_TECHNIQUE)
    R4  host_topology            X -BACKS-> Y, X <-SHARES_MECHANISM_WITH-> Y

Honesty rules (why the numbers look the way they do):
- Every output is `inferred`, so the core caps it at 0.70 and `_Graph.edge` renders it dashed amber.
  Requiredness is almost never observable (a pair shows a param was SENT, not that it is mandatory),
  so REQUIRES_PARAM sits at 0.45-0.50 and every downstream hop multiplies that down.
- Every output states its `rule` (`id@version`) and `because` (premise edge ids), so "why do we
  believe this?" is one lookup, and a buggy rule's output is found with `details.rule = X`.
- No outcome is ever fabricated: a chain with no technique match and no hypothesis stays open-ended.

Mechanics: rules run inside `rebuild_graph` after the adapters, human replay and the review overlay,
and before `link_hosts`/`prioritize`/`orphans_to_root`. They are pure functions of the in-memory
graph, re-derived from scratch every rebuild, so retiring a premise (a deleted artifact, a human
rejection) retires its conclusions in the same rebuild (the persistence layer tombstones what
vanished). They never touch the DB and never import `recon_graph` (no import cycle).
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Callable

from app.services import graph_ontology as ont

LEAK_CLASSES = ont.LEAK_CLASSES
INPUT_CLASSES = ont.INPUT_CLASSES
ACTION_PATH_RE = re.compile(r"(recover|reset|forgot|confirm|verify|activate|change[-_]?(password|email)|login|token|otp|2fa|mfa|invite|unlock|delete)", re.I)
ACTION_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
IMPACT = ont.IMPACT

# Fan-out caps: a hub identifier (`uuid` leaked by 500 endpoints, required by 500) must not explode
# into 250k edges. Truncation is reported in the rebuild result (`truncated`), never silent.
MAX_LEAKERS_PER_FIELD = 20
MAX_REQUIRERS_PER_FIELD = 20
MAX_CHAINS = 100  # COMPLETES_ATTACK_CHAIN edges per rebuild
MAX_PREMISES = 5  # premise ids / via_endpoints kept per derived edge
MAX_HOSTS_PER_FIELD = 8  # hosts compared per shared identifier field (28 pairs max)

ENABLES = ("ENABLES_CROSS_HOST_CHAIN", "ENABLES_CHAIN_STEP")
_ARROW = re.compile(r"\s*(?:->|=>|→)\s*")
_METHOD_PREFIX = re.compile(r"^(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+", re.I)
_URL_ORIGIN = re.compile(r"^https?://[^/\s]+", re.I)
_API_HOST = re.compile(r"(^|[.-])(api|gateway|backend|svc|graphql)([.-]|$)", re.I)
# Field keys that are an identity MECHANISM on their own (not merely a class): `order_uuid` is a uuid
# CLASS but not "the user uuid", so only these exact keys give two hosts a shared mechanism.
_MECHANISM = {"uuid": "user-uuid", "user_id": "user-id", "account_id": "account-id"}


# ── ref parsing and small helpers ────────────────────────────────────────────

def endpoint_parts(ref: str) -> tuple[str, str, str] | None:
    """Split an `endpoint:METHOD host/path` ref into `(method, host, path)`; None when it is not one.

    Why: endpoints are keyed by their ref, and hosts/paths drive the same-host vs cross-host decision
    and the action-path gate. Edge cases: a host-only ref (`endpoint:GET host`) gives path "/"; a
    ref without the `METHOD ` prefix (hand-built or legacy) is rejected rather than guessed.
    """
    if not isinstance(ref, str) or not ref.startswith("endpoint:"):
        return None
    method, sep, rest = ref[len("endpoint:"):].partition(" ")
    if not sep or not rest:
        return None
    host, slash, path = rest.partition("/")
    return method.upper(), host.lower(), "/" + path if slash else "/"


def endpoint_host(ref: str) -> str | None:
    """Host of an `endpoint:METHOD host/path` ref (lowercase), or None when the ref is not an endpoint."""
    parts = endpoint_parts(ref)
    return parts[1] if parts else None


def _edges(g, *relations):
    """Snapshot list of `((src, rel, dst), edge)` for the given predicates.

    A list (not a generator) because rules add edges while they work; mutating `g.edges` during
    iteration would raise. ponytail: one O(E) scan per call (~10 per rebuild); index by relation if
    a profile ever shows it.
    """
    wanted = set(relations)
    return [(key, edge) for key, edge in g.edges.items() if key[1] in wanted]


def _usable(rows):
    """Keep only rows whose edge may serve as a premise (not rejected by a human, not quarantined)."""
    return [(key, edge) for key, edge in rows if ont.edge_usable(edge)]


def _eid(g, key) -> str:
    """Deterministic id of the edge `key = (src, rel, dst)`; how rules cite premises before they are inserted."""
    return ont.edge_id(g.program_id, key[0], key[1], key[2])


def _field_class(g, ref: str) -> str | None:
    """Semantic class of a `data_field:<key>` node (node metadata first, else re-derived from the key)."""
    node = g.nodes.get(ref)
    if not node:
        return None
    return node["metadata"].get("semantic_class") or ont.field_key(node["key"])[1]


def _conf(edge: dict) -> float:
    """Numeric confidence of an in-memory edge; 0.0 when missing so sorting/min() never see None."""
    return float(edge.get("confidence") or 0.0)


def _latest(*times) -> datetime | None:
    """Newest non-None timestamp: an inferred edge became true when its LAST premise did."""
    known = [t for t in times if isinstance(t, datetime)]
    return max(known) if known else None


def _evidence(edge: dict) -> str | None:
    """The premise edge's evidence ref, reused on the derived edge so the conclusion cites its source."""
    return edge.get("evidence_ref")


def _bump(trunc: dict, rule_id: str, dropped: int) -> None:
    """Record `dropped` items cut by a fan-out cap under the rule's name (no-op for 0)."""
    if dropped > 0:
        trunc[rule_id] = trunc.get(rule_id, 0) + dropped


def _chain_conf(*edges: dict) -> float:
    """Confidence of a conclusion drawn from premises: weakest premise x 0.9, rounded; core caps at 0.70."""
    return min(0.70, round(min(_conf(e) for e in edges) * 0.9, 2))


# ── R0 / R0b: which endpoints need which identifier ──────────────────────────

def requires_action_request(g, trunc: dict) -> None:
    """R0 requires_action_request@1: `B -ACCEPTS_PARAM-> F` on a state-changing action => `B -REQUIRES_PARAM-> F`.

    Inputs: ACCEPTS_PARAM edges whose source endpoint uses POST/PUT/PATCH/DELETE on a path matching
    ACTION_PATH_RE (recover/reset/confirm/login/otp/...), and whose field class is in LEAK_CLASSES
    (an identifier, not a free-text parameter). Output: REQUIRES_PARAM {param, basis:
    identifier_in_action_request}, inferred 0.50. Premise (`because`): the ACCEPTS_PARAM edge.
    Why only 0.50: a captured request proves a param was SENT, never that it is mandatory.
    Edge cases: GET requests and non-action paths yield nothing (so `/api/ping` never requires
    anything); a rejected/quarantined ACCEPTS edge is skipped; a `code`/`otp` field (class token)
    also qualifies, which is harmless unless something leaks that exact field.
    """
    for key, edge in _usable(_edges(g, "ACCEPTS_PARAM")):
        parts = endpoint_parts(key[0])
        if not parts or parts[0] not in ACTION_METHODS or not ACTION_PATH_RE.search(parts[2]):
            continue
        if _field_class(g, key[2]) not in LEAK_CLASSES:
            continue
        g.edge(key[0], "REQUIRES_PARAM", key[2], "inferred", _evidence(edge),
               props={"param": g.nodes[key[2]]["key"], "basis": "identifier_in_action_request"},
               rule="requires_action_request@1", because=[_eid(g, key)], confidence=0.50,
               valid_at=edge.get("valid_at"),
               reason="State-changing action request carries an identifier parameter",
               confidence_reason="a sent parameter is not proof it is required")


def requires_attack_path(g, trunc: dict) -> None:
    """R0b requires_attack_path@1: a hypothesis `attack_path` "... -> F -> path" => `B -REQUIRES_PARAM-> F`.

    Inputs: hypothesis nodes with an `attack_path` split on `->`, `=>` or the arrow character. The
    LAST token (optional HTTP method, `https://host` origin and `?query` stripped, slashes trimmed, lowercased) must be a segment-aligned
    path suffix of a known endpoint B; the token before it must resolve through `ont.field_key` to a
    data_field node that already exists. Output: REQUIRES_PARAM {param, basis: hypothesis_attack_path},
    inferred 0.45, evidence `portal:hypothesis:<id>`, `because` = the edge anchoring the hypothesis
    in the graph (its `targeted_by`/`suggests` parent), so the premise list is never empty.
    Corroboration: when R0 fired on the same edge the core noisy-ORs 0.50 and 0.45 to 0.725 and
    caps it at 0.70 (two independent hints, still just inferred).
    Edge cases: a one-token path, an unclassified or unknown field, or no matching endpoint emits
    nothing; a suffix matching more than MAX_REQUIRERS_PER_FIELD endpoints is truncated and counted.
    """
    wanted: dict[str, list] = {}  # "/recover/confirm" -> [(hypothesis ref, field ref, created_at)]
    for ref, node in g.nodes.items():
        if node["kind"] != "hypothesis" or not node["metadata"].get("attack_path"):
            continue
        tokens = [t for t in _ARROW.split(str(node["metadata"]["attack_path"]).strip()) if t.strip()]
        if len(tokens) < 2:
            continue
        # An agent may write the last step as "POST https://host/path?x=1": keep only the path.
        last = _URL_ORIGIN.sub("", _METHOD_PREFIX.sub("", tokens[-1].strip()).strip()).split("?", 1)[0]
        suffix = last.strip().strip("/").lower()
        key, klass = ont.field_key(tokens[-2].strip())
        field = f"data_field:{key}"
        if suffix and klass and field in g.nodes:
            wanted.setdefault("/" + suffix, []).append((ref, field, node["metadata"].get("created_at")))
    if not wanted:
        return
    anchors: dict[str, list] = {}  # hypothesis ref -> its parent edge keys (suggests / targeted_by)
    for key, _edge in _edges(g, "targeted_by", "suggests"):
        anchors.setdefault(key[2], []).append(key)
    matches: dict[str, list] = {}  # suffix -> [endpoint refs]
    for ref, node in g.nodes.items():
        if node["kind"] != "endpoint":
            continue
        parts = endpoint_parts(ref)
        path = parts[2].lower().rstrip("/") if parts else ""
        for suffix in wanted:
            if path.endswith(suffix):
                matches.setdefault(suffix, []).append(ref)
    for suffix, claims in sorted(wanted.items()):
        endpoints = sorted(matches.get(suffix, []))
        _bump(trunc, "requires_attack_path", len(endpoints) - MAX_REQUIRERS_PER_FIELD)
        for endpoint in endpoints[:MAX_REQUIRERS_PER_FIELD]:
            for hyp_ref, field, created_at in claims:
                parents = sorted(anchors.get(hyp_ref, []))
                g.edge(endpoint, "REQUIRES_PARAM", field, "inferred", f"portal:hypothesis:{g.nodes[hyp_ref]['key']}",
                       props={"param": g.nodes[field]["key"], "basis": "hypothesis_attack_path"},
                       rule="requires_attack_path@1", because=[_eid(g, parents[0])] if parents else None,
                       confidence=0.45, valid_at=created_at,
                       reason="Hypothesis attack_path names this identifier as the endpoint's input",
                       confidence_reason="a hypothesis claims the parameter is required; nothing observed it")


# ── R1 / R2: leaks satisfy requirements, requirements enable hops ────────────

def leak_satisfies_requirement(g, trunc: dict) -> None:
    """R1 leak_satisfies_requirement@1: some endpoint leaks F and another requires F => `F -SATISFIES_REQUIRED_PARAM-> B`.

    Inputs: usable LEAKS_FIELD_FROM_INPUT edges (leakers L(F), top MAX_LEAKERS_PER_FIELD by confidence)
    and usable REQUIRES_PARAM edges (requirers Q(F), top MAX_REQUIRERS_PER_FIELD) on the SAME
    data_field node. Output per requirer B with at least one leaker A != B: SATISFIES {target:
    "METHOD host/path", target_param: F.key, impact: IMPACT[class(F)], via_endpoints: leaker refs
    (cap 5)}; confidence = min(0.70, round(min(best leak, requires) * 0.9, 2)). `because` =
    [leak edge ids (cap 5), the requires edge id].
    Edge cases: joins are on NODE identity, never on class, so a leaked `order_uuid` never satisfies a
    required `uuid`; a self-loop (leaker == requirer) is excluded and contributes nothing; a class
    with no IMPACT entry is skipped; truncated fan-out is counted under this rule's name.
    """
    leaks: dict[str, list] = {}
    for key, edge in _usable(_edges(g, "LEAKS_FIELD_FROM_INPUT")):
        leaks.setdefault(key[2], []).append((key, edge))
    needs: dict[str, list] = {}
    for key, edge in _usable(_edges(g, "REQUIRES_PARAM")):
        needs.setdefault(key[2], []).append((key, edge))
    for field in sorted(set(leaks) & set(needs)):
        impact = IMPACT.get(_field_class(g, field))
        if not impact:
            continue
        by_strength = lambda row: (-_conf(row[1]), row[0][0])  # noqa: E731 - strongest first, ref as tiebreak
        leakers, requirers = sorted(leaks[field], key=by_strength), sorted(needs[field], key=by_strength)
        _bump(trunc, "leak_satisfies_requirement",
              max(0, len(leakers) - MAX_LEAKERS_PER_FIELD) + max(0, len(requirers) - MAX_REQUIRERS_PER_FIELD))
        leakers, requirers = leakers[:MAX_LEAKERS_PER_FIELD], requirers[:MAX_REQUIRERS_PER_FIELD]
        for req_key, req_edge in requirers:
            sources = [row for row in leakers if row[0][0] != req_key[0]]
            if not sources:
                continue
            best = sources[0][1]
            via = [row[0][0] for row in sources[:MAX_PREMISES]]
            g.edge(field, "SATISFIES_REQUIRED_PARAM", req_key[0], "inferred", _evidence(best),
                   props={"target": req_key[0].partition(":")[2], "target_param": g.nodes[field]["key"],
                          "impact": impact, "via_endpoints": via},
                   rule="leak_satisfies_requirement@1",
                   because=[_eid(g, row[0]) for row in sources[:MAX_PREMISES]] + [_eid(g, req_key)],
                   confidence=_chain_conf(best, req_edge),
                   valid_at=_latest(best.get("valid_at"), req_edge.get("valid_at")),
                   reason="An endpoint leaks the identifier another endpoint requires",
                   confidence_reason="weakest premise (leak or requirement) x 0.9")


def satisfy_enables_step(g, trunc: dict) -> None:
    """R2 satisfy_enables_step@1: `F -SATISFIES-> B` and leaker A in via_endpoints => `A -ENABLES_*-> B`.

    Output per (A, B): ENABLES_CROSS_HOST_CHAIN {from_host, to_host, via_field, impact} when the hosts
    differ, else ENABLES_CHAIN_STEP {host, via_field, impact}. `because` = [A's LEAKS edge id, the
    SATISFIES edge id]; confidence = min(0.70, round(min(leak, satisfies) * 0.9, 2)); valid_at = the
    newer premise. Edge cases: a self-loop (A == B) yields nothing; a leaker whose LEAKS edge is no
    longer usable (rejected, quarantined) is skipped even though the SATISFIES edge still lists it;
    an endpoint ref without a host cannot be placed same/cross-host and is skipped.
    """
    for sat_key, sat in _usable(_edges(g, "SATISFIES_REQUIRED_PARAM")):
        field, target = sat_key[0], sat_key[2]
        to_host = endpoint_host(target)
        for leaker in sat["props"].get("via_endpoints") or []:
            leak = g.edges.get((leaker, "LEAKS_FIELD_FROM_INPUT", field))
            from_host = endpoint_host(leaker)
            if leaker == target or leak is None or not ont.edge_usable(leak) or not from_host or not to_host:
                continue
            via_field, impact = g.nodes[field]["key"], sat["props"].get("impact")
            if from_host != to_host:
                rel = "ENABLES_CROSS_HOST_CHAIN"
                props = {"from_host": from_host, "to_host": to_host, "via_field": via_field, "impact": impact}
            else:
                rel = "ENABLES_CHAIN_STEP"
                props = {"host": from_host, "via_field": via_field, "impact": impact}
            g.edge(leaker, rel, target, "inferred", _evidence(leak), props=props,
                   rule="satisfy_enables_step@1", because=[_eid(g, (leaker, "LEAKS_FIELD_FROM_INPUT", field)), _eid(g, sat_key)],
                   confidence=_chain_conf(leak, sat), valid_at=_latest(leak.get("valid_at"), sat.get("valid_at")),
                   reason=f"{leaker.partition(':')[2]} leaks the {via_field} that {target.partition(':')[2]} requires",
                   confidence_reason="weakest premise (leak or satisfaction) x 0.9")


# ── R3: where a chain ends ───────────────────────────────────────────────────

def _outcome_node(g, text: str, source: str = "rule") -> tuple[str, str, int] | None:
    """Create/merge the `outcome:<slug>` node for `text`; return `(ref, label, severity)` or None.

    Uses the same `ont.outcome_for` as the hypothesis ingest, so a hypothesis' HAS_IMPACT edge and a
    chain's COMPLETES edge land on ONE node ("0-Click ATO" -> `outcome:0-click-ato`).
    """
    found = ont.outcome_for(text)
    if not found:
        return None
    key, label, severity = found
    ref = g.node(f"outcome:{key}", "outcome", key, label, "inferred", source, severity=severity)
    return ref, g.nodes[ref]["label"], g.nodes[ref]["metadata"].get("severity", severity)


def _claimed_impacts(g) -> tuple[dict, dict, dict]:
    """Index what hypotheses/findings claim: `(attached, impacts, tails)`.

    `impacts[claim_ref] = (confidence, outcome_ref, edge)` is the strongest usable HAS_IMPACT of each
    claim (the outcome source; a claim without one is ignored). `attached[endpoint_ref]` = those
    claim refs wired to the endpoint by `targeted_by`/`affected_by`. `tails[claim_ref]` = the
    lowercased attack_path text of hypothesis claims, for the "path ends with T's last two segments"
    match. One function so R3 reads a single consistent snapshot.
    """
    impacts: dict[str, tuple] = {}
    for key, edge in _usable(_edges(g, "HAS_IMPACT")):
        best = impacts.get(key[0])
        if best is None or (_conf(edge), key[2]) > (best[0], best[1]):
            impacts[key[0]] = (_conf(edge), key[2], edge)
    attached: dict[str, list] = {}
    for key, _edge in _usable(_edges(g, "targeted_by", "affected_by")):
        if key[2] in impacts and key[0].startswith("endpoint:"):
            attached.setdefault(key[0], []).append(key[2])
    tails = {ref: " ".join(str(g.nodes[ref]["metadata"].get("attack_path") or "").lower().split())
             for ref in impacts if g.nodes[ref]["kind"] == "hypothesis" and g.nodes[ref]["metadata"].get("attack_path")}
    return attached, impacts, tails


def chain_complete_outcome(g, trunc: dict) -> None:
    """R3 chain_complete_outcome@1: an endpoint that ENABLES-chains ends in an outcome and a technique.

    For each endpoint T that is the target of a usable ENABLES edge (strongest via_field first):
    1. Technique: `ont.technique_for(path(T), class(via_field))` (recovery_identifier_abuse /
       idor_id_chaining / token_chaining); emits `T -USES_TECHNIQUE-> technique {basis: chain_table}`.
    2. Outcome, in order: (a) a hypothesis/finding wired to T (targeted_by/affected_by) or whose
       attack_path ends with T's last two path segments, taking its HAS_IMPACT outcome, basis
       `hypothesis` at 0.60 (evidence = that claim); (b) else the technique's default outcome, basis
       `technique_default` at 0.40; (c) else NOTHING (the chain stays open-ended: the system never
       fabricates impact).
    3. Emits `T -COMPLETES_ATTACK_CHAIN-> outcome {technique, outcome: label, via_field, basis}` with
       `because` = the ENABLES edge ids that carry the chosen via_field.
    Edge cases: a hypothesis outcome with no technique-table match still completes the chain with
    technique "unclassified" (the claim is the hypothesis' own); at most MAX_CHAINS completions per
    rebuild (counted when truncated); a rejected HAS_IMPACT edge is not an outcome source.
    """
    into: dict[str, list] = {}
    for key, edge in _usable(_edges(g, *ENABLES)):
        into.setdefault(key[2], []).append((key, edge))
    if not into:
        return
    attached, impacts, tails = _claimed_impacts(g)
    for done, target in enumerate(sorted(into)):
        if done >= MAX_CHAINS:
            _bump(trunc, "chain_complete_outcome", len(into) - MAX_CHAINS)
            break
        parts = endpoint_parts(target)
        if not parts:
            continue
        rows = sorted(into[target], key=lambda row: (-_conf(row[1]), row[0][0]))
        technique = via = None
        for key, edge in rows:  # strongest hop that matches a table row decides the technique
            field = edge["props"].get("via_field")
            matched = ont.technique_for(parts[2], ont.field_key(field)[1])
            if matched:
                technique, via = matched, field
                break
        via = via or rows[0][1]["props"].get("via_field")
        enabling = [row for row in rows if row[1]["props"].get("via_field") == via]
        because = [_eid(g, row[0]) for row in enabling[:MAX_PREMISES]]
        newest = _latest(*(row[1].get("valid_at") for row in enabling))
        evidence = _evidence(enabling[0][1])
        tech_ref = None
        if technique:
            tech_ref = g.node(f"technique:{technique['id']}", "technique", technique["id"], technique["label"],
                              "inferred", "rule", cwe_id=technique["cwe"])
            g.edge(target, "USES_TECHNIQUE", tech_ref, "inferred", evidence, props={"basis": "chain_table"},
                   rule="chain_complete_outcome@1", because=because, valid_at=newest,
                   reason="Path and carried identifier match a known chain technique",
                   confidence_reason="chain-table pattern match, not observed")
            if technique["cwe"]:
                # Entity resolution: a hypothesis cites the weakness class `technique:cwe-<n>`, the chain table names the
                # technique `recovery_identifier_abuse`. Without this edge they are unrelated nodes and the hypothesis
                # never joins the attack chain it describes. Same key/label scheme as recon_graph._technique_node.
                weakness = g.node(f"technique:cwe-{technique['cwe']}", "technique", f"cwe-{technique['cwe']}",
                                  f"CWE-{technique['cwe']}", "inferred", "rule", cwe_id=technique["cwe"])
                g.edge(tech_ref, "IMPLEMENTS_WEAKNESS", weakness, "inferred", evidence, props={"basis": "chain_table"},
                       rule="chain_complete_outcome@1", because=because, valid_at=newest, confidence=0.7,
                       reason=f"The chain-table row for {technique['id']} declares CWE-{technique['cwe']}",
                       confidence_reason="chain-table declaration, not observed")

        last_two = "/".join(parts[2].strip("/").lower().split("/")[-2:])
        # The attack_path must END with the endpoint's last two segments on a token boundary, so
        # "... -> xrecover/confirm" or "... -> reconfirm" does not claim "/recover/confirm" or "/confirm".
        ends_with = re.compile(r"(?:^|[\s/>])" + re.escape(last_two) + r"/?$") if last_two else None
        claims = list(attached.get(target, [])) + [ref for ref, tail in tails.items()
                                                   if ends_with and ends_with.search(tail) and ref not in attached.get(target, [])]
        best = max(claims, key=lambda ref: (impacts[ref][0], g.nodes[impacts[ref][1]]["metadata"].get("severity", 0), ref), default=None)
        if best:
            outcome_ref, basis, confidence = impacts[best][1], "hypothesis", 0.60
            claim = g.nodes[best]
            evidence = f"portal:{claim['kind']}:{claim['key']}"
            why = f"outcome stated by {claim['kind']} {claim['key']}"
            outcome = (outcome_ref, g.nodes[outcome_ref]["label"])
        elif technique:
            made = _outcome_node(g, technique["outcome"])
            if not made:
                continue
            basis, confidence, why = "technique_default", 0.40, "technique default; no hypothesis states an outcome"
            outcome = (made[0], made[1])
        else:
            continue  # open-ended chain: no technique, no claim -> no invented impact
        g.edge(target, "COMPLETES_ATTACK_CHAIN", outcome[0], "inferred", evidence,
               props={"technique": technique["id"] if technique else "unclassified", "outcome": outcome[1],
                      "via_field": via, "basis": basis},
               rule="chain_complete_outcome@1", because=because, confidence=confidence, valid_at=newest,
               reason="Chain of leaked identifiers ends at this endpoint", confidence_reason=why)


# ── R4: host topology ────────────────────────────────────────────────────────

def host_topology(g, trunc: dict) -> None:
    """R4 host_topology@1: lift endpoint chains and shared identifiers to host-level facts.

    (a) For each host pair X -> Y with a usable ENABLES_CROSS_HOST_CHAIN edge: one
    `X -BACKS-> Y {role, via_fields, endpoints}` where role is `api_backend` if X's name matches
    `(^|[.-])(api|gateway|backend|svc|graphql)([.-]|$)` else `data_supplier`.
    (b) One `SHARES_MECHANISM_WITH(min, max) {field, mechanism}` per host pair that shares an identity
    field: either a cross-host chain carried it, or two to MAX_HOSTS_PER_FIELD hosts touch the field
    node (uuid / user_id / account_id only) through ACCEPTS_PARAM, RETURNS_FIELD or LEAKS_FIELD_FROM_INPUT.
    Mechanism: user-uuid | user-id | account-id (other fields use their key). Confidence 0.55 (default
    inferred 0.50 is not enough: a chain already observed data flowing between the two hosts).
    Emitted once per pair (props first-wins, `because` unions every premise), so two routes to the same
    fact are not double counted by the core's noisy-OR.
    Edge cases: hosts without a node in the graph are skipped; fan-out over a field is cut at
    MAX_HOSTS_PER_FIELD hosts and counted; a self pair (same host) is impossible by construction.
    """
    backs: dict[tuple, dict] = {}  # (from_host, to_host) -> {fields, sources, ids, evidence, valid}
    shares: dict[tuple, dict] = {}  # sorted host pair -> {fields: {key: [premise ids]}, evidence, valid}

    def note_share(host_a, host_b, field_key_, ids, evidence, valid_at):
        """Record that the (unordered) host pair shares `field_key_`, unioning premise ids per field.

        Why: one SHARES_MECHANISM_WITH edge per pair is emitted at the end, so several routes to the
        same fact (a chain and a shared-field scan) must merge here instead of double counting.
        """
        entry = shares.setdefault(tuple(sorted((host_a, host_b))), {"fields": {}, "evidence": evidence, "valid": []})
        entry["fields"].setdefault(field_key_, [])
        entry["fields"][field_key_].extend(i for i in ids if i not in entry["fields"][field_key_])
        entry["valid"].append(valid_at)

    for key, edge in sorted(_usable(_edges(g, "ENABLES_CROSS_HOST_CHAIN")), key=lambda row: row[0]):
        props = edge["props"]
        src_host, dst_host, field = props.get("from_host"), props.get("to_host"), props.get("via_field")
        if not (src_host and dst_host and field) or f"host:{src_host}" not in g.nodes or f"host:{dst_host}" not in g.nodes:
            continue
        entry = backs.setdefault((src_host, dst_host), {"fields": set(), "sources": set(), "ids": [], "evidence": _evidence(edge), "valid": []})
        entry["fields"].add(field)
        entry["sources"].add(key[0])
        entry["ids"].append(_eid(g, key))
        entry["valid"].append(edge.get("valid_at"))
        note_share(src_host, dst_host, field, [_eid(g, key)], _evidence(edge), edge.get("valid_at"))

    touched: dict[str, dict] = {}  # identity field ref -> {host: [edge ids]}
    for key, edge in _usable(_edges(g, "ACCEPTS_PARAM", "RETURNS_FIELD", "LEAKS_FIELD_FROM_INPUT")):
        if g.nodes.get(key[2], {}).get("key") in _MECHANISM and (host := endpoint_host(key[0])) and f"host:{host}" in g.nodes:
            touched.setdefault(key[2], {}).setdefault(host, []).append((key, edge))
    for field in sorted(touched):
        hosts = sorted(touched[field])
        _bump(trunc, "host_topology", len(hosts) - MAX_HOSTS_PER_FIELD)
        hosts = hosts[:MAX_HOSTS_PER_FIELD]
        for i, host_a in enumerate(hosts):
            for host_b in hosts[i + 1:]:
                (key_a, edge_a), (key_b, edge_b) = sorted(touched[field][host_a])[0], sorted(touched[field][host_b])[0]
                note_share(host_a, host_b, g.nodes[field]["key"], [_eid(g, key_a), _eid(g, key_b)],
                           _evidence(edge_a), _latest(edge_a.get("valid_at"), edge_b.get("valid_at")))

    for (src_host, dst_host), entry in sorted(backs.items()):
        role = "api_backend" if _API_HOST.search(src_host) else "data_supplier"
        g.edge(f"host:{src_host}", "BACKS", f"host:{dst_host}", "inferred", entry["evidence"],
               props={"role": role, "via_fields": sorted(entry["fields"]), "endpoints": len(entry["sources"])},
               rule="host_topology@1", because=entry["ids"][:MAX_PREMISES], confidence=0.55, valid_at=_latest(*entry["valid"]),
               reason=f"{src_host} endpoints supply identifiers that {dst_host} endpoints require",
               confidence_reason="cross-host chain observed upstream; the role is inferred from the host name")
    for (host_a, host_b), entry in sorted(shares.items()):
        field = sorted(entry["fields"])[0]
        ids = [i for ids_ in entry["fields"].values() for i in ids_]
        g.edge(f"host:{host_a}", "SHARES_MECHANISM_WITH", f"host:{host_b}", "inferred", entry["evidence"],
               props={"field": field, "mechanism": _MECHANISM.get(field, field.replace("_", "-"))},
               rule="host_topology@1", because=ids[:MAX_PREMISES], confidence=0.55, valid_at=_latest(*entry["valid"]),
               reason=f"Both hosts handle the same {field} identifier",
               confidence_reason="same identifier field on both hosts; ownership of the mechanism is inferred")


# ── runner ───────────────────────────────────────────────────────────────────

# Ordered: R0/R0b feed R1, R1 feeds R2, R2 feeds R3 and R4. Re-ordering breaks the dependency chain.
RULES: list[tuple[str, int, Callable]] = [
    ("requires_action_request", 1, requires_action_request),
    ("requires_attack_path", 1, requires_attack_path),
    ("leak_satisfies_requirement", 1, leak_satisfies_requirement),
    ("satisfy_enables_step", 1, satisfy_enables_step),
    ("chain_complete_outcome", 1, chain_complete_outcome),
    ("host_topology", 1, host_topology),
]


def run_rules(g, after_rule: Callable | None = None) -> dict:
    """Run every rule in order against the in-memory graph; return `{rule_id: items_dropped_by_caps}`.

    `after_rule()` (optional) is called after a rule that added edges: `rebuild_graph` passes the
    review overlay so a human verdict on a rule-derived premise (e.g. a rejected REQUIRES_PARAM) is
    visible to the NEXT rule in this same pass, instead of its descendants being derived anyway and
    only the premise being flagged afterwards. Rules are monotone and recompute from scratch, so a
    rule that finds nothing simply emits nothing; builtin rules are not failure-isolated (an
    exception is a bug and aborts the rebuild before anything is persisted).
    """
    trunc: dict[str, int] = {}
    for _rule_id, _version, rule in RULES:
        before = len(g.edges)
        rule(g, trunc)
        if after_rule and len(g.edges) != before:
            after_rule()
    return trunc


# ── chain walker (query time) ────────────────────────────────────────────────
# Chains are NOT stored nodes: they are paths over the `chain`-family edges the rules above wrote, found
# when asked, so a retired/rejected edge drops out of every chain on the next query with no cleanup.

COMPLETES = "COMPLETES_ATTACK_CHAIN"
CHAIN_MAX_OUT_EDGES = 25  # ENABLES edges followed out of one endpoint (strongest first)
CHAIN_MAX_FOUND = 50      # chains returned by find_chains at most
CHAIN_CANDIDATE_CAP = 500  # raw paths collected before sorting; a bound on a pathological dense graph
OPEN_CHAIN_SEVERITY = 5   # severity assumed for a chain with no stated outcome


def _edge_view(row) -> dict:
    """Flatten a relationship row (ORM row or any object with the same attributes) into the walker's edge dict.

    `derivation` is the stored one (observed/inferred/human); `proven` is the stricter "may be treated
    as evidence": observed, human, or an inferred edge a human confirmed. Confidence falls back to the
    derivation default for legacy rows with no score so scores never multiply by None.
    """
    details = row.details or {}
    derivation = details.get("derivation") or row.assertion
    confidence = row.confidence_score if row.confidence_score is not None else ont.DERIVATION_CONFIDENCE.get(derivation, (0.5,))[0]
    return {"id": row.id, "src": row.source_ref, "rel": row.relation, "dst": row.target_ref, "props": row.props or {},
            "derivation": derivation, "confidence": float(confidence), "details": details,
            "review_status": details.get("review_status") or "unreviewed",
            "proven": derivation in ("observed", "human") or details.get("review_status") == "confirmed_by_human"}


def _chain_id(edge_ids) -> str:
    """Stable chain id: `c_` + sha1 of the ordered edge ids. Edge ids are deterministic, so it survives rebuilds."""
    return "c_" + hashlib.sha1("|".join(edge_ids).encode()).hexdigest()[:10]


def _premises(chain_edge: dict, by_id: dict) -> list[dict]:
    """Expand an edge's `because` ids into `{edge_id, fact, derivation, confidence}` (ids no longer stored are skipped)."""
    out = []
    for eid in chain_edge["details"].get("because") or []:
        row = by_id.get(eid)
        if row is not None:
            view = _edge_view(row)
            out.append({"edge_id": eid, "fact": ont.render_fact(view["rel"], view["src"], view["dst"], view["props"]),
                        "derivation": view["derivation"], "confidence": round(view["confidence"], 2)})
    return out


def _next_step(hops: list[dict], completes: dict | None) -> str:
    """One concrete instruction for the first unproven hop: which request to replay and which edge to record the verdict on.

    Why: a chain is inferred, so the hunter must replay it before reporting. The verdict target is the
    hop's SATISFIES premise (the join that "this leaked id fits that param") when it has one, else the hop
    edge. Fully proven chains say so. An open chain (no outcome) also asks for the impact to be stated.
    """
    tail = ", then record the verdict with bb_graph_record_learning relation_review relationship:{}"
    for i, hop in enumerate(hops, 1):
        if hop["proven"]:
            continue
        satisfies = next((p for p in hop["premises"] if "satisfies required param" in p["fact"]), None)
        field = hop["via_field"] or "identifier"
        src, dst = hop["from"].partition(":")[2], hop["to"].partition(":")[2]  # drop the `endpoint:` kind prefix
        what = (f"replay the {field} returned by {src} into the {field} param of {dst}"
                if hop["via_field"] else f"replay {src} then {dst} end to end")
        step = f"verify hop {i}: {what}" + tail.format(satisfies["edge_id"] if satisfies else hop["edge_id"])
        return step if completes else step + "; no outcome is stated yet, so also log a hypothesis with impact_hypothesis"
    if completes and not completes["proven"]:
        # Every hop is vouched for, but the outcome edge ("this chain ends in <outcome>") is a separate inferred claim.
        return (f"verify the outcome: replay the chain end to end and confirm it yields {completes['outcome']}"
                + tail.format(completes["edge_id"]))
    return "all hops and the outcome are proven: replay the chain end to end and report it" if completes else \
        "all hops are proven but no outcome is stated: log a hypothesis with impact_hypothesis"


def find_chains(rows, nodes, from_ref: str | None = None, outcome: str | None = None, host: str | None = None,
                min_confidence: float = 0.0, include_inferred: bool = True, max_depth: int = 6,
                limit: int = CHAIN_MAX_FOUND, as_of: datetime | None = None) -> tuple[list[dict], bool]:
    """Find attack chains: paths over ENABLES_* edges, ending in a COMPLETES_ATTACK_CHAIN outcome. Pure (no DB).

    `rows`: relationship rows (ORM or any object with id/source_ref/relation/target_ref/props/details/
    assertion/confidence_score/valid_at/invalid_at/expired_at). `nodes`: ref -> entity (needs `.label`
    and `.details`) used only for outcome severity. Returns `(chains, truncated)`.

    What counts: only live (or live at `as_of`, world time), non-rejected, non-quarantined edges of the
    `chain` family are walked; structural, provenance and every other edge is ignored. A DFS starts from
    `from_ref` (exact ref or substring) or every endpoint that has an outgoing ENABLES edge, follows at
    most `max_depth` ENABLES hops (0 -> no chains), never revisits an endpoint within one path (cycle
    safe) and follows at most 25 strongest edges per endpoint. A path is reported when its last endpoint
    has COMPLETES edges (one chain per outcome) or when it cannot be extended (an open chain,
    `outcome: None`, severity 5); prefixes are not reported separately. Without `from_ref`, a chain
    that is a strict suffix of a longer chain with the same outcome is dropped (the longer one already shows it),
    judged AFTER the filters so a suffix stays when the longer chain it would hide fails them.

    Score = product of the confidence of every ENABLES hop and the COMPLETES edge x severity/10, so the
    0.70 cap on inferred edges already penalises guesses. `proven` is true only when every ENABLES hop is
    observed, human or human-confirmed (`proven_hops` counts them) AND the COMPLETES outcome edge is too
    (an open chain has no outcome edge to prove); `derivation` is observed / mixed /
    inferred over all edges including COMPLETES. Filters: `min_confidence` is applied to the chain SCORE,
    `outcome` is a case-insensitive substring of the outcome label (open chains never match),
    `host` must be one of the chain's hosts, `include_inferred=False` drops any chain containing an edge
    that is not proven. `truncated` is True when a bound (out-edge cap, candidate cap, `limit`) cut results.
    Sorted by score desc, then fewer hops, then id. Each hop carries its `premises` (the `because` edges).
    """
    rows = list(rows)
    when = as_of
    enables: dict[str, list[dict]] = {}
    completes: dict[str, list[dict]] = {}
    truncated = False
    for row in rows:
        if row.relation not in ENABLES and row.relation != COMPLETES:
            continue
        view = _edge_view(row)
        if not ont.edge_live(row, when) or not ont.edge_usable(view):
            continue
        (completes if row.relation == COMPLETES else enables).setdefault(view["src"], []).append(view)
    for bucket in enables.values():
        bucket.sort(key=lambda e: (-e["confidence"], e["dst"]))
    needle = (from_ref or "").lower()
    starts = sorted(ref for ref in enables if not needle or ref == from_ref or needle in ref.lower())
    found: list[tuple[list[dict], dict | None]] = []

    def walk(node: str, path: list[dict], visited: frozenset) -> None:
        """DFS step: report the path ending at `node` if it completes or is maximal, then extend it (bounded)."""
        nonlocal truncated
        if len(found) >= CHAIN_CANDIDATE_CAP:
            truncated = True
            return
        nexts = [e for e in enables.get(node, []) if e["dst"] not in visited] if len(path) < max_depth else []
        if len(enables.get(node, [])) > CHAIN_MAX_OUT_EDGES:
            truncated = True
            nexts = nexts[:CHAIN_MAX_OUT_EDGES]
        if path:
            ends = completes.get(node, [])
            for done in ends:
                found.append((path, done))
            if not ends and not nexts:
                found.append((path, None))
        for edge in nexts:
            walk(edge["dst"], path + [edge], visited | {edge["dst"]})

    if max_depth >= 1:
        for start in starts:
            walk(start, [], frozenset({start}))
    needed = {pid for path, _done in found for edge in path for pid in edge["details"].get("because") or []}
    index = {row.id: row for row in rows if row.id in needed} if needed else {}
    chains = []
    for path, done in found:
        edges = path + ([done] if done else [])
        severity = OPEN_CHAIN_SEVERITY
        out = None
        if done:
            node = nodes.get(done["dst"])
            severity = (node.details.get("severity") if node is not None else None) or OPEN_CHAIN_SEVERITY
            out = {"ref": done["dst"], "label": done["props"].get("outcome") or (node.label if node is not None else done["dst"]),
                   "severity": severity}
        score = 1.0
        for edge in edges:
            score *= edge["confidence"]
        hosts: list[str] = []
        for edge in path:
            for ref in (edge["src"], edge["dst"]):
                if (h := endpoint_host(ref)) and h not in hosts:
                    hosts.append(h)
        hops = []
        for edge in path:
            hops.append({"edge_id": edge["id"], "predicate": edge["rel"], "from": edge["src"], "to": edge["dst"],
                         "via_field": edge["props"].get("via_field"), "props": edge["props"], "derivation": edge["derivation"],
                         "confidence": round(edge["confidence"], 2), "review_status": edge["review_status"],
                         "proven": edge["proven"], "fact": ont.render_fact(edge["rel"], edge["src"], edge["dst"], edge["props"]),
                         "premises": _premises(edge, index)})
        proven_edges = [e["proven"] for e in edges]
        completes_view = None
        if done:
            completes_view = {"edge_id": done["id"], "predicate": COMPLETES, "to": done["dst"], "derivation": done["derivation"],
                              "confidence": round(done["confidence"], 2), "review_status": done["review_status"],
                              "proven": done["proven"], "outcome": out["label"],
                              "fact": ont.render_fact(COMPLETES, done["src"], done["dst"], done["props"])}
        chains.append({
            "chain_id": _chain_id([e["id"] for e in edges]), "score": round(score * severity / 10, 3), "outcome": out,
            "technique": done["props"].get("technique") if done else None,
            "derivation": "observed" if all(proven_edges) else "inferred" if not any(proven_edges) else "mixed",
            # Proven = every hop AND the outcome edge vouched for. Counting only the ENABLES hops let one
            # confirmed hop report "NEXT all hops are proven" while the outcome claim stayed a 0.40 guess.
            "proven": all(h["proven"] for h in hops) and (completes_view is None or completes_view["proven"]),
            "proven_hops": sum(h["proven"] for h in hops),
            "cross_host": any(h["predicate"] == "ENABLES_CROSS_HOST_CHAIN" for h in hops) or len(hosts) > 1,
            "hosts": hosts, "hops": hops, "completes": completes_view, "next_step": _next_step(hops, completes_view),
            "_ids": [e["id"] for e in edges]})
    wanted = (outcome or "").lower()
    chains = [c for c in chains
              if c["score"] >= (min_confidence or 0)
              and (not wanted or (c["outcome"] and wanted in c["outcome"]["label"].lower()))
              and (not host or host.lower() in c["hosts"])
              and (include_inferred or c["derivation"] == "observed")]
    # Dedupe AFTER the filters: a suffix must survive when the longer chain it hides fails min_confidence / include_inferred.
    if not from_ref:  # drop a chain whose edge list is a strict suffix of a longer chain (that passed the filters) with the same outcome
        suffixes = {(c["outcome"] or {}).get("ref"): set() for c in chains}
        for c in chains:
            for i in range(1, len(c["_ids"])):
                suffixes[(c["outcome"] or {}).get("ref")].add(tuple(c["_ids"][i:]))
        chains = [c for c in chains if tuple(c["_ids"]) not in suffixes[(c["outcome"] or {}).get("ref")]]
    chains.sort(key=lambda c: (-c["score"], len(c["hops"]), c["chain_id"]))
    if len(chains) > limit:
        chains, truncated = chains[:limit], True
    for c in chains:
        del c["_ids"]
    return chains, truncated


_TAG = {"observed": "obs", "human": "hum", "inferred": "~inf", "structural": "str"}


def _short(number: float) -> str:
    """Two-decimal number without the leading zero (0.342 -> ".34"), the compact grammar's number format."""
    return f"{number:.2f}".lstrip("0")


def derivation_tag(derivation: str, confidence: float, review: str = "") -> str:
    """Compact provenance tag for a line: `[obs .85]`, `[~inf .63]` (tilde = inferred/amber), `[~inf .95 ok]` when human-confirmed.

    Shared by the chain text and the neighbour-query text so both read the same.
    """
    sure = " ok" if review == "confirmed_by_human" else ""
    return "[%s %s%s]" % (_TAG.get(derivation, derivation), _short(confidence), sure)


def render_chains_text(chains: list[dict], more: int = 0, budget_chars: int = 3000) -> tuple[str, bool]:
    """Render chains in the token-lean text grammar; return `(text, truncated)`.

    At most 6 lines per chain: a header (`CHAIN id score s proven k/n -> outcome (technique) cross-host a>b`),
    up to 4 numbered steps (each hop's premise facts, or the hop's own fact when it has none, then the
    completing edge; extra steps collapse into one "+n more" line), and a ` NEXT` line. Chains are added
    while they fit `budget_chars` (the first is always kept); the rest become one overflow line telling the
    caller how to narrow the query. `more` = chains the caller already cut by its own limit. An empty
    list renders "no attack chains found".
    """
    if not chains:
        return "no attack chains found", False
    blocks = []
    for c in chains:
        outcome = f"{c['outcome']['label']} ({c['technique']})" if c["outcome"] else "(no outcome yet)"
        header = (f"CHAIN {c['chain_id']} score {_short(c['score'])} proven {c['proven_hops']}/{len(c['hops'])} -> {outcome}"
                  + (" cross-host " + ">".join(c["hosts"]) if c["cross_host"] else ""))
        steps, seen = [], set()
        for hop in c["hops"]:
            own = {"edge_id": hop["edge_id"], "fact": hop["fact"], "derivation": hop["derivation"], "confidence": hop["confidence"]}
            # A hop shows its premises (why we believe it); a hop with none, or one a human vouched for, shows itself too.
            for p in ([own] if not hop["premises"] or hop["proven"] else []) + hop["premises"]:
                if p["edge_id"] not in seen:
                    seen.add(p["edge_id"])
                    review = hop["review_status"] if p["edge_id"] == hop["edge_id"] else ""
                    steps.append(f"{p['fact']} {derivation_tag(p['derivation'], p['confidence'], review)}")
        if c["completes"]:
            done = c["completes"]
            steps.append(f"{c['hops'][-1]['to'].partition(':')[2]} completes attack chain -> {c['outcome']['label']} "
                         f"{derivation_tag(done['derivation'], done['confidence'], done['review_status'])}")
        if len(steps) > 4:
            steps = steps[:3] + [f"... +{len(steps) - 3} more steps (use fmt=full)"]
        blocks.append("\n".join([header, *(f" {i} {s}" for i, s in enumerate(steps, 1)), f" NEXT {c['next_step']}"]))
    kept, size = [], 0
    for block in blocks:
        if kept and size + len(block) + 1 > budget_chars:
            break
        kept.append(block)
        size += len(block) + 1
    dropped = len(blocks) - len(kept) + more
    text = "\n".join(kept)
    if dropped:
        text += f"\n...+{dropped} more; narrow with from_ref=/outcome=/min_confidence="
    return text, bool(dropped)
