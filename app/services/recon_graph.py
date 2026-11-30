"""Recon knowledge graph: typed nodes + typed, directional, property-carrying edges anchored at the program root.

Derived index, rebuilt idempotently from the workspace `recon/` files and the
portal DB (assets, recon entries, endpoints, observations, hypotheses, findings, HTTP-pair artifacts).
Stored in the existing TargetEntity / TargetRelationship tables; mirrored to
`recon/GRAPH.generated.{jsonl,md}` for agents that only have a shell.

Edges are facts, not hyperlinks: each has a predicate registered in `graph_ontology` (domain, range,
props), a derivation (observed | inferred | structural | human), a numeric confidence, provenance
(`evidence_ref`, `details.extractor`, `because`) and, for temporal predicates, a validity window.
Direction follows meaning: a fact edge such as `endpoint -LEAKS_FIELD_FROM_INPUT-> data_field` or
`data_field -SATISFIES_REQUIRED_PARAM-> endpoint` is directional by what it says, NOT parent -> child.
Navigation is separate: only predicates flagged `lineage` in the registry count as "parent" edges, so
`lineage()` and `orphans_to_root()` walk those (incoming) and every node still has a path back to
`program:<slug>` through a lineage edge or the root `contains` fallback. Chain/topology facts never
shortcut lineage. Refs are `<kind>:<key>`.

Layout: `graph_ontology` (registry, entity-resolution keys), `graph_ingest` (HTTP-pair adapter),
`graph_infer` (rules R0..R4 + chain walker); this module keeps `_Graph`, adapters/rebuild order,
persistence (bi-temporal), review overlay and queries. See documentations/system/20-recon-engine.md,
section "Hunt knowledge graph (recon_graph)".

Scale ceiling: historical URLs (100k+) and bulk portal endpoints are NOT nodes; they are
counted on the host node (url_count/endpoint_count + a sample). Everything else is one node per natural key.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import math
import re
import csv
import threading
from collections import deque, OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from app import db
from app.models import (Artifact, Asset, AuthSession, CoverageCheck, Endpoint, Finding, Hypothesis,
                        HuntLearningEvent, Identity, PipelineJob, Program, ProgramWebhook, ReconEntry,
                        TargetEntity, TargetRelationship, WebhookCallback, Observation)
from app.services import graph_infer, graph_ingest, graph_ontology as ont
from app.workspaces import _atomic_write, ensure_program_workspace

HOST_RE = re.compile(r"^[a-z0-9_-]+(\.[a-z0-9_-]+)+$")
HOST_IN_TEXT = re.compile(r"[a-z0-9][a-z0-9_-]*(?:\.[a-z0-9_-]+)*\.[a-z]{2,}")
CVE_RE = re.compile(r"CVE-\d{4}-\d{4,}", re.I)
SECRET_ASSIGNMENT_RE = re.compile(r"(?i)\b(password|passwd|token|secret|api[_-]?key|authorization|cookie|session|credential|private[_-]?key|email|phone)\b(\s*[:=]\s*)[^\s,;&]+")
SECRET_QUERY_RE = re.compile(r"(?i)([?&](?:token|secret|password|pass|key|auth|signature|sig|session|credential|email|phone|mobile|access[_-]?token|refresh[_-]?token)=)[^&#]*")
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
BEARER_RE = re.compile(r"(?i)\bBearer\s+[^\s,;]+")
JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
URL_SAMPLE = 25
COVERAGE_CAP = 5000  # CoverageCheck rows turned into EXERCISED edges per rebuild (newest first)
# Pseudo-TLDs: file names that look like hosts ("main.js", "robots.txt"). Real TLDs (py, md, sh, rs, io, zip, mov) are NOT listed.
FILE_EXTENSIONS = frozenset("js css json html htm txt png jpg jpeg gif svg map xml woff woff2 ttf ico php asp aspx jsp "
                            "yml yaml log csv".split())
MAX_GENERIC_FILE_BYTES = 5 * 1024 * 1024
GRAPH_SCHEMA_VERSION = 9  # v9: review-gate by actor_type, anchored field classes, recon signals joined to hosts/tech/endpoints, IMPLEMENTS_WEAKNESS/OBSERVED_ON; v8: chain inference rules (REQUIRES/SATISFIES/ENABLES/COMPLETES/BACKS/SHARES, outcome+technique nodes); v7: http_pairs adapter (data_field nodes, ACCEPTS/RETURNS/LEAKS/EVIDENCES), parameter entries -> data_field; v6: typed reconnection edges (S3), junk-host fix; v5: typed predicates, numeric confidence, props/valid_at
CVE_CAP = 10  # top CVEs (by score) linked per host; the rest are only counted (cve_total)
DERIVED = ("observed", "inferred", "structural")  # manual assertions survive a rebuild
LEARNING_EVENT_TYPES = {"skill_recall", "knowledge_recall", "relation_review", "next_action", "action_outcome",
                        "observation_review", "hypothesis_outcome", "learning_feedback"}
LEARNING_OUTCOMES = {"used", "not_used", "helpful", "not_helpful", "correct", "incorrect", "corrected",
                     "confirmed", "inconclusive", "completed", "blocked", "false_positive", "recommended"}


def _utcnow() -> datetime:
    """Naive-UTC "now" (the DB convention). The single clock the graph uses.

    Why a function: tests freeze time by patching `recon_graph._utcnow`, and `_Graph` reads it ONCE
    per build (`g.now`) so every valid_at default, tombstone and history entry of one rebuild shares
    one instant instead of drifting across a slow build.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _ref(kind: str, key: str) -> str:
    key = str(key)
    if len(kind) + len(key) + 1 > 190:
        key = key[:150] + "~" + hashlib.sha1(key.encode()).hexdigest()[:8]
    return f"{kind}:{key}"


def graph_entity_dict(entity: TargetEntity) -> dict:
    data = entity.to_dict()
    data["ref"] = _ref(entity.kind, entity.canonical_key)
    return data


def norm_host(value) -> str | None:
    """'https://*.A.com:443/x' -> 'a.com'; None when it is not host-shaped.

    Also None when the last label is a file extension (`main.js`, `robots.txt`, `app.min.js`): the
    free-text host regex matches file names, and every such false host used to become an orphan
    `host:` node that corrupted linkage counts. Only FILE_EXTENSIONS that are not real TLDs are
    rejected (`x.io`, `api.example.py` still pass).
    """
    v = str(value or "").strip().lower()
    v = re.sub(r"^[a-z]+://", "", v).split("/")[0].split("?")[0]
    v = re.sub(r":\d+$", "", v).lstrip("*.")
    return v if HOST_RE.match(v) and v.rpartition(".")[2] not in FILE_EXTENSIONS else None


def _safe_text(value):
    value = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(value))
    value = re.sub(r"(?i)(https?://)[^/@\s]+:[^/@\s]+@", r"\1[redacted]@", value)
    value = EMAIL_RE.sub("[redacted-email]", value)
    value = BEARER_RE.sub("Bearer [redacted]", value)
    value = JWT_RE.sub("[redacted-token]", value)
    value = SECRET_ASSIGNMENT_RE.sub(r"\1\2[redacted]", value)
    return SECRET_QUERY_RE.sub(r"\1[redacted]", value)


def _validate_corrected_props(relation: str, raw) -> dict:
    """Validate the optional `corrected_props` of a human/agent edge assertion.

    Why strict: a person or agent can fix the call, so a bad prop is an error with the allowed names
    rather than a silently-dropped value. Rules: a flat object of scalars (str/int/float/bool), at
    most 16 props, each string <= 200 chars, every name declared by the predicate's registry entry.
    Values go through `_safe_record` (secret redaction) before storage. Returns {} when absent.
    Edge case: a legacy predicate declares no props, so any corrected_props for it is rejected.
    """
    if raw in (None, "", {}):
        return {}
    declared = ont.PREDICATES[relation]["props"]
    if not isinstance(raw, dict) or len(raw) > 16:
        raise ValueError("corrected_props must be an object with at most 16 properties")
    for name, value in raw.items():
        if name not in declared:
            raise ValueError(f"{relation} has no property {name!r}; declared properties: {sorted(declared) or 'none'}")
        if isinstance(value, bool) or not isinstance(value, (str, int, float)) or (isinstance(value, str) and len(value) > 200):
            raise ValueError(f"corrected_props.{name} must be a scalar (string up to 200 characters)")
    return _safe_record(dict(raw))


def create_learning_event(program: Program, data: dict, actor_type: str):
    """Persist attributed feedback; references must already belong to this program.

    `outcome=corrected` also writes a durable `human` TargetRelationship (id = deterministic edge id,
    confidence 0.95, valid_at now) that survives rebuilds; it is refused for `agent`/`tool` actors
    (trust boundary, see `_apply_reviews`). That path is strict: the relation must be a
    registered predicate (any case; resolved canonically), both nodes must exist, the pair must fit the
    predicate's domain/range, and the optional `corrected_props` (flat scalars) must name declared
    props and supply the required ones; otherwise ValueError lists what is registered. The load cache
    is dropped so the new edge is queryable at once.
    """
    event_type = str(data.get("event_type") or "").strip()
    outcome = str(data.get("outcome") or "").strip()
    actor = _safe_text(str(data.get("actor") or ("agent" if actor_type == "agent" else "")).strip())[:100]
    rationale = _safe_text(re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(data.get("rationale") or "").strip()))[:4000]
    if event_type not in LEARNING_EVENT_TYPES or actor_type not in {"human", "agent", "tool"}:
        raise ValueError("unsupported learning event or actor type")
    if outcome not in LEARNING_OUTCOMES:
        raise ValueError("unsupported learning outcome")
    if not actor or not rationale:
        raise ValueError("actor and rationale are required")
    subject_ref = str(data.get("subject_ref") or "").strip()[:200] or None
    evidence_ref = str(data.get("evidence_ref") or "").strip()[:200] or None
    subject_label = _safe_text(str(data.get("subject_label") or "").strip())[:300]
    if subject_ref:
        if subject_ref.startswith("relationship:"):
            subject = TargetRelationship.query.filter_by(
                id=subject_ref.partition(":")[2], program_id=program.id).first()
            exists = bool(subject)
            if subject and not subject_label:
                subject_label = f"{subject.source_ref} —{subject.relation}→ {subject.target_ref}"
        else:
            kind, sep, key = subject_ref.partition(":")
            subject = TargetEntity.query.filter_by(program_id=program.id, kind=kind, canonical_key=key).first() if sep else None
            exists = bool(subject)
            if kind == "next_action" and not exists:
                subject = HuntLearningEvent.query.filter_by(
                    id=key, program_id=program.id, event_type="next_action").first()
                exists = bool(subject)
            if subject and not subject_label:
                subject_label = subject.label if isinstance(subject, TargetEntity) else subject.details.get("action", "Next action")
        if not exists:
            raise ValueError("subject reference does not exist in this program graph")
    if event_type == "relation_review" and not str(subject_ref or "").startswith("relationship:"):
        raise ValueError("relation review requires a relationship selected from this program graph")
    if event_type == "relation_review" and outcome not in {"correct", "incorrect", "corrected", "inconclusive"}:
        raise ValueError("relation review outcome must be correct, incorrect, corrected, or inconclusive")
    if event_type == "relation_review" and outcome in {"correct", "incorrect", "corrected"} and not (
        evidence_ref and (evidence_ref.startswith("recon/") or ":" in evidence_ref)
    ):
        raise ValueError("a decisive relationship review must cite a program source or graph node")
    if event_type == "next_action" and not str(data.get("action") or "").strip():
        raise ValueError("next_action requires a concrete action description")
    if event_type == "next_action" and outcome != "recommended":
        raise ValueError("next_action outcome must be recommended; record execution with action_outcome")
    if event_type == "action_outcome" and not str(subject_ref or "").startswith("next_action:"):
        raise ValueError("action_outcome must reference a next_action node")
    corrected = None
    if outcome == "corrected" and actor_type != "human":
        # A correction writes a durable `human` assertion (0.95, survives every rebuild, outranks observed
        # twins). An agent/tool steered by untrusted target content must not be able to mint those.
        raise ValueError("outcome 'corrected' asserts a durable human fact and needs a human actor; "
                         "agents and tools should record 'incorrect' or 'inconclusive' with their evidence and let a human correct it")
    if outcome == "corrected":
        source_ref = str(data.get("corrected_source_ref") or "").strip()[:200]
        raw_relation = str(data.get("corrected_relation") or "").strip()
        target_ref = str(data.get("corrected_target_ref") or "").strip()[:200]
        def graph_ref_exists(ref):
            kind, sep, key = ref.partition(":")
            return bool(sep and TargetEntity.query.filter_by(program_id=program.id, kind=kind, canonical_key=key).first())
        if not graph_ref_exists(source_ref) or not graph_ref_exists(target_ref) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", raw_relation):
            raise ValueError("a correction needs valid source and target nodes and a relation name")
        relation = ont.canonical_predicate(raw_relation)
        known = ", ".join(ont.registered_names())
        if relation is None:
            raise ValueError(f"{raw_relation!r} is not a registered predicate; use one of the registered predicates: {known}")
        if ont.PREDICATES[relation]["symmetric"] and target_ref < source_ref:
            source_ref, target_ref = target_ref, source_ref  # symmetric facts are stored once, sorted
        corrected_props = _validate_corrected_props(relation, data.get("corrected_props"))
        problems = ont.validate_edge(relation, source_ref.partition(":")[0], target_ref.partition(":")[0], corrected_props)
        if problems:
            raise ValueError(f"{relation} cannot join {source_ref} -> {target_ref}: {', '.join(problems)}; "
                             f"registered predicates: {known}")
        if subject_ref and subject_ref.startswith("relationship:"):
            original = TargetRelationship.query.filter_by(id=subject_ref.partition(":")[2], program_id=program.id).first()
            if original and (source_ref, relation, target_ref) == (original.source_ref, original.relation, original.target_ref):
                raise ValueError("the correction matches the original relationship; use outcome 'correct'")
        # Only a LIVE row blocks the correction. A retired (tombstoned) derived row is history: the human
        # may re-assert that fact, and the tombstone is dropped below (it shares the key and the id).
        if TargetRelationship.query.filter_by(program_id=program.id, source_ref=source_ref,
                                               relation=relation, target_ref=target_ref).filter(
                TargetRelationship.invalid_at.is_(None), TargetRelationship.expired_at.is_(None)).first():
            raise ValueError("the corrected relationship already exists in this program graph")
        corrected = (source_ref, relation, target_ref)
    if evidence_ref and evidence_ref.startswith("recon/"):
        source_path = evidence_ref[6:].split(":", 1)[0].split("#", 1)[0]
        recon = ensure_program_workspace(program) / "recon"
        try:
            resolved = (recon / source_path).resolve(strict=True)
            resolved.relative_to(recon.resolve())
            if not resolved.is_file():
                raise ValueError
        except (OSError, ValueError):
            raise ValueError("evidence path does not exist in this program's recon workspace") from None
    elif evidence_ref and ":" in evidence_ref:
        kind, _, key = evidence_ref.partition(":")
        exists = bool(TargetEntity.query.filter_by(program_id=program.id, kind=kind, canonical_key=key).first())
        if kind == "portal":
            parts = evidence_ref.split(":")
            if len(parts) >= 3:
                source_kind, row_id = parts[1], parts[2]
                models = {"asset": Asset, "observation": Observation, "hypothesis": Hypothesis,
                          "finding": Finding, "artifact": Artifact, "identity": Identity,
                          "auth_session": AuthSession, "webhook": ProgramWebhook,
                          "recon_entry": ReconEntry, "pipeline_job": PipelineJob}
                model = models.get(source_kind)
                if source_kind == "endpoint" and row_id.isdigit():
                    exists = bool(Endpoint.query.join(Asset).filter(Endpoint.id == int(row_id), Asset.program_id == program.id).first())
                elif source_kind == "webhook_callback" and row_id.isdigit():
                    exists = bool(WebhookCallback.query.join(ProgramWebhook).filter(
                        WebhookCallback.id == int(row_id), ProgramWebhook.program_id == program.id).first())
                elif model and row_id.isdigit():
                    exists = bool(model.query.filter_by(id=int(row_id), program_id=program.id).first())
        if not exists:
            raise ValueError("evidence reference does not exist in this program")
    details = {}
    for key in ("skill_ref", "next_action_status", "review_status", "consumer", "run_ref", "owner", "action"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            details[key] = _safe_text(value.strip())[:1000 if key == "action" else 300]
    if details.get("owner") not in (None, "human", "agent", "tool"):
        raise ValueError("owner must be human, agent, or tool")
    if details.get("next_action_status") not in (None, "recommended", "queued", "started", "completed", "blocked", "skipped"):
        raise ValueError("unsupported next-action status")
    if corrected:
        details.update(corrected_source_ref=corrected[0], corrected_relation=corrected[1],
                       corrected_target_ref=corrected[2])
    event = HuntLearningEvent(program_id=program.id, event_type=event_type, actor_type=actor_type,
                              actor=actor, subject_ref=subject_ref, subject_label=subject_label,
                              evidence_ref=evidence_ref, rationale=rationale, outcome=outcome,
                              details=details)
    db.session.add(event)
    db.session.flush()
    if event_type == "next_action":
        details["action_ref"] = _ref("next_action", event.id)
        event.details = details
    if corrected:
        source_ref, relation, target_ref = corrected
        TargetRelationship.query.filter(  # drop a retired derived twin so the human row can take its key and id
            TargetRelationship.program_id == program.id, TargetRelationship.source_ref == source_ref,
            TargetRelationship.relation == relation, TargetRelationship.target_ref == target_ref,
            TargetRelationship.invalid_at.isnot(None)).delete(synchronize_session=False)
        db.session.add(TargetRelationship(
            id=ont.edge_id(program.id, source_ref, relation, target_ref),  # same id a derived twin would get
            program_id=program.id, source_ref=source_ref, relation=relation, target_ref=target_ref,
            assertion="human", evidence_ref=f"learning_event:{event.id}",
            confidence_score=ont.DERIVATION_CONFIDENCE["human"][0],
            valid_at=_utcnow(),
            props=corrected_props,
            details={"derivation": "human", "review_status": "confirmed_by_human",
                     "confidence": "high", "confidence_reason": "human assertion",
                     "evidence_refs": [f"learning_event:{event.id}"],
                     "reason": rationale, "producer": actor, "review_event": event.id},
        ))
    db.session.commit()
    with _GRAPH_LOAD_CACHE_LOCK:  # the new human row must be visible to queries without a rebuild
        _GRAPH_LOAD_CACHE.pop(program.id, None)
    return event


# Detail keys that are recomputed or merged explicitly on a duplicate-key write (never first-wins copied).
_MERGE_SKIP = {"evidence_refs", "reasons", "derivation", "review_status", "confidence", "reason",
               "confidence_reason", "contrib", "because", "schema_violation", "schema_violations"}


def _naive_utc(value):
    """datetime | ISO-8601 string | None -> naive UTC datetime (the DB convention), None if unparseable.

    Why: adapters hand us source timestamps in whatever shape the source had ("...Z", offsets,
    already-parsed datetimes); the DateTime columns are naive UTC, so normalise once at the boundary.
    """
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value


class _Graph:
    """In-memory build of one program's graph; persisted by `rebuild_graph`.

    Every edge in the system passes through `edge()`, the single choke point where the predicate
    registry (graph_ontology) validates, clamps confidence and merges duplicates.
    """

    def __init__(self, program: Program):
        self.slug = program.workspace_slug or str(program.id)
        self.program_id = program.id
        self.now = _utcnow()  # one build timestamp for the whole rebuild (see _utcnow)
        self.extractor = None  # "adapter:<name>" while an adapter runs; edge() stamps it into details.extractor
        self.sandboxed = False  # True while a NON-builtin (extension) adapter runs: node()/edge() then enforce the adapter contract
        self.root = _ref("program", self.slug)
        self.nodes: dict[str, dict] = {}
        self.edges: dict[tuple, dict] = {}
        self.stats: dict[str, int] = {}  # counters adapters want surfaced in the rebuild result (e.g. skipped rows)
        self.node(self.root, "program", self.slug, program.name, "observed", "program",
                  graph_schema_version=GRAPH_SCHEMA_VERSION)

    def node(self, ref, kind, key, label, assertion="observed", source="", **meta):
        ref, key, label, source = _safe_text(ref), _safe_text(key), _safe_text(label), _safe_text(source)
        meta = {k: _safe_record(v) if isinstance(v, (str, list, dict)) else v for k, v in meta.items()}
        cur = self.nodes.get(ref)
        if cur is None and self.sandboxed and (kind not in ont.KIND_CLASS or assertion == "human"):
            # Adapter contract (docs 20-recon-engine): an extension adapter may only create REGISTERED or
            # `x_` kinds (`ont.register_kind`) and never a `human` node. The node is not created and the
            # refusal is counted, so a later edge to it is quarantined as `missing_node` instead of the
            # graph silently growing nodes the ontology cannot classify.
            self.stats["adapter_nodes_rejected"] = self.stats.get("adapter_nodes_rejected", 0) + 1
            return ref
        if cur:
            cur["metadata"].update({k: v for k, v in meta.items() if v not in (None, "", [], {})})
            cur["sources"].add(source)
            return ref
        self.nodes[ref] = {"ref": ref, "kind": kind, "key": str(key)[:190], "label": str(label)[:300],
                           "assertion": assertion, "sources": {source},
                           "metadata": {k: v for k, v in meta.items() if v not in (None, "", [], {})}}
        return ref

    @staticmethod
    def _merge_multi(spec, mine: dict, theirs: dict) -> None:
        """Fold `theirs` into `mine`: multi props (input -> inputs) union into a sorted list, others first-wins.

        Why: the unique key (src, rel, dst) cannot hold two parallel edges that differ in one prop, so
        a registry `multi` map says which prop becomes a list. `inputs` exists only when more than one
        distinct value was seen; `input` always holds the first sorted value. Documented limitation:
        only props named in `multi` merge; every other prop keeps its first-written value.
        """
        multi = spec["multi"] if spec else {}
        for name, value in theirs.items():
            if name not in multi and name not in multi.values():
                mine.setdefault(name, value)
        for single, plural in multi.items():
            values = {str(v) for src in (mine, theirs) for v in ([*src.get(plural, [])] + [src.get(single)])
                      if v not in (None, "", [], {})}
            if values:
                ordered = sorted(values)
                mine[single] = ordered[0]
                if len(ordered) > 1:
                    mine[plural] = ordered
                else:
                    mine.pop(plural, None)

    def edge(self, src, rel, dst, assertion="observed", evidence=None, *, props=None, confidence=None,
             confidence_reason=None, rule=None, because=None, valid_at=None, keep_trust=False, **details):
        """Add or merge one typed, directional, property-carrying edge (the only way edges are created).

        Steps: canonicalise the predicate -> order symmetric endpoints -> validate against the registry
        (a violating edge is *quarantined*, never dropped: stored as inferred, confidence <= 0.30,
        review_status needs_review, `details.schema_violation`) -> compute numeric confidence
        (a legacy string `confidence="high"` is the producer's own rating, kept as
        `producer_confidence`; the number comes from the derivation default and is capped:
        inferred <= 0.70, observed <= 0.95) -> redact props -> merge with an existing edge of the
        same key.

        Merge rules: evidence/reasons/because union; props first-wins except registry `multi` props;
        higher rank wins the derivation (human > observed > inferred > structural); for semantic
        families confidence is noisy-OR over DISTINCT (extractor/rule, evidence) contributions, so
        re-running the same rule on the same evidence never inflates it. A human edge keeps its
        confidence. Structural/provenance edges keep cheap first-wins merging (hundreds of thousands).
        Provenance/time: `details.extractor` is `rule:<rule>` when `rule` is given, else the running
        adapter (`adapter:<name>`, set by `_run_adapters`). `valid_at` is the SOURCE's own timestamp
        (ISO string or datetime, normalised to naive UTC); on merge the EARLIEST non-null value wins (a
        fact has held since the first time it was observed, whatever order the sources are read in), and
        rebuild fills a missing one for temporal predicates (prior row, else the build clock).
        Adapter contract (enforced here, not just documented): while a NON-builtin adapter runs
        (`self.sandboxed`), `human` is quarantined (reserved for the learning-event path; any adapter),
        a semantic edge with no `evidence` is quarantined (`missing_evidence`), and an edge whose
        endpoint node does not exist is quarantined (`missing_node:<ref>`). Quarantine = the usual
        inferred / <= 0.30 / needs_review treatment, so nothing an extension writes can become a
        permanent or trusted fact. Builtin adapters are trusted code and are not checked for these.
        `keep_trust=True` is for `replay_human` only: a stored HUMAN row that fails the registry check
        (a v4 free-form relation) keeps assertion=human, its confidence and its review_status, and is
        only FLAGGED with `schema_violation`: a human's verdict is never silently downgraded.
        Edge cases: self-loops are dropped; if the first write was quarantined and a later write for
        the same key is valid, the valid write replaces it.
        """
        if src == dst:
            return
        name = ont.canonical_predicate(rel)
        spec = ont.PREDICATES.get(name) if name else None
        rel = name or rel
        if spec and spec["symmetric"] and dst < src:
            src, dst = dst, src
        evidence = _safe_text(evidence) if evidence else None
        props = {k: v for k, v in (props or {}).items() if v not in (None, "", [], {})}
        violations = ont.validate_edge(rel, src.partition(":")[0], dst.partition(":")[0], props)
        if assertion == "human" and self.extractor and not keep_trust:
            violations.append("human_reserved")  # only the learning-event path may author `human` facts
        if self.sandboxed:
            if (spec is None or spec["family"] not in ont.NON_SEMANTIC_FAMILIES) and not evidence:
                violations.append("missing_evidence")
            violations.extend(f"missing_node:{ref}" for ref in (src, dst) if ref not in self.nodes)
        trusted_violation = bool(violations) and keep_trust and assertion == "human"
        if violations and not trusted_violation:
            assertion = "inferred"
        # Numeric confidence: only a number is honoured; a string is the producer's own label.
        # (a bare word like "high"/"low"; anything else is not a rating and is ignored, so no redaction pass is needed)
        producer_conf = confidence.strip().lower() if isinstance(confidence, str) and confidence.strip().isalpha() and len(confidence) <= 20 else None
        requested = confidence if isinstance(confidence, (int, float)) and not isinstance(confidence, bool) else None
        score = ont.clamp_confidence(requested, assertion, spec["cap"] if spec else None)
        if violations and not trusted_violation:
            score = min(score, ont.QUARANTINE_CAP)
        why = _safe_text(confidence_reason)[:200] if confidence_reason else f"{assertion} default"
        if requested is not None and score < round(float(requested), 4):
            why += f"; clamped from {requested} to {score} ({'schema violation' if violations and not trusted_violation else assertion + ' cap'})"
        review = {"observed": "supported", "inferred": "needs_review", "structural": "structural"}.get(assertion, "unreviewed")
        reason = _safe_text(details.pop("reason", "Navigation membership only" if assertion == "structural" else f"Derived from {evidence}" if evidence else "Generated from source records"))
        # Who produced this edge: a rule (`rule:<id>@<version>`), an explicit caller value, else the
        # adapter the runner is currently executing (`adapter:<name>`). None for human replay.
        extractor = f"rule:{rule}" if rule else (details.get("extractor") or self.extractor)
        edge_details = {
            "derivation": assertion, "review_status": review,
            "confidence": ont.confidence_label(score), "confidence_reason": why,
            "reason": reason,
            "evidence_refs": [evidence] if evidence else [],
            "reasons": [reason] if reason else [],
            **{k: _safe_record(v) if isinstance(v, (str, list, dict)) else v for k, v in details.items() if v not in (None, "", [], {})},
        }
        if producer_conf:
            edge_details["producer_confidence"] = producer_conf
        if extractor:
            edge_details["extractor"] = _safe_text(extractor)[:100]
        if rule:
            edge_details["rule"] = _safe_text(rule)[:80]
        if because:
            edge_details["because"] = [_safe_text(str(b))[:200] for b in because][:20]  # premise edge ids; redacted defensively
        if violations:
            edge_details.update(schema_violation=violations[0], schema_violations=violations[:5])
            if not trusted_violation:
                edge_details["review_status"] = "needs_review"
        semantic = bool(spec) and spec["family"] not in ont.NON_SEMANTIC_FAMILIES and not violations
        contrib_key = [str(extractor or ""), evidence]
        if semantic:
            edge_details["contrib"] = [{"by": contrib_key[0], "ref": evidence, "c": score}]
        safe_props = _safe_record(props) if props else {}
        if spec and spec["multi"] and safe_props:  # normalise a first write (inputs=[a,b] -> input=a, inputs=[a,b])
            normalised: dict = {}
            self._merge_multi(spec, normalised, safe_props)
            safe_props = normalised
        key = (src, rel, dst)
        existing = self.edges.get(key)
        if existing is not None and existing["details"].get("schema_violation") and not violations:
            existing = None  # a valid write supersedes a quarantined first write
        if existing is None:
            self.edges[key] = {"assertion": assertion, "evidence_ref": evidence, "details": edge_details,
                               "props": safe_props, "confidence": score, "valid_at": _naive_utc(valid_at)}
            return
        current = existing["details"]
        for field in ("evidence_refs", "reasons", "because"):
            extra = edge_details.get(field) or []
            if extra:
                have = current.setdefault(field, [])
                have.extend(x for x in extra if x not in have)
        for name_, value in edge_details.items():
            if name_ not in _MERGE_SKIP and value not in (None, "", [], {}):
                current.setdefault(name_, value)
        if safe_props:
            self._merge_multi(spec, existing["props"], safe_props)
        # Earliest known time wins: pairs are read in upload order, not in `Occurred at` order, so first-writer-wins
        # would pin a fact to a LATER observation and break as_of queries about the earlier one.
        seen_at = [t for t in (existing.get("valid_at"), _naive_utc(valid_at)) if t is not None]
        existing["valid_at"] = min(seen_at) if seen_at else None
        was_human = existing["assertion"] == "human"
        upgraded = ont.MERGE_RANK.get(assertion, 0) > ont.MERGE_RANK.get(existing["assertion"], 0)
        if semantic and not was_human:
            contribs = current.setdefault("contrib", [])
            known = next((c for c in contribs if [c["by"], c["ref"]] == contrib_key), None)
            if known is None and len(contribs) < 20:
                contribs.append({"by": contrib_key[0], "ref": evidence, "c": score})
            elif known is not None and score > known["c"]:
                known["c"] = score
        if upgraded:
            existing.update(assertion=assertion, evidence_ref=evidence)
            current.update(derivation=assertion, review_status=edge_details["review_status"], reason=reason,
                           confidence_reason=why)
            existing["confidence"] = score
        final = existing["assertion"]
        # A human-confirmed edge keeps its 0.95 floor: a later rule re-asserting the same fact adds a
        # contribution but must not pull the verdict back down to the inferred 0.70 cap.
        confirmed = current.get("review_status") == "confirmed_by_human"
        if semantic and not was_human and final != "human" and not confirmed:
            existing["confidence"] = ont.clamp_confidence(
                ont.noisy_or(c["c"] for c in current.get("contrib", [])), final, spec["cap"] if spec else None)
            if len(current.get("contrib", [])) > 1:
                current["confidence_reason"] = f"noisy-OR of {len(current['contrib'])} independent contributions"
        current["confidence"] = ont.confidence_label(existing["confidence"])

    def host(self, name, source, **meta):
        return self.node(_ref("host", name), "host", name, name, "observed", source, **meta)

    def known_host(self, name) -> str | None:
        """Ref of the host node for `name` ONLY if some adapter already created it, else None.

        Why: typed edges that reach a host from a URL (identity login, session base_url) must not
        invent hosts, or every third-party login page would become a graph node. Normalises like
        `norm_host` (scheme/port/wildcard stripped, file names rejected). Edge case: a bare IP counts
        as a host only if an adapter made it one.
        """
        host = norm_host(name)
        ref = _ref("host", host) if host else None
        return ref if ref in self.nodes else None

    def link_hosts(self):
        """Attach each host to its nearest known ancestor host, else the root."""
        hosts = {n["key"] for n in self.nodes.values() if n["kind"] == "host"}
        for name in hosts:
            parts = name.split(".")
            parent = next((".".join(parts[i:]) for i in range(1, len(parts) - 1) if ".".join(parts[i:]) in hosts), None)
            self.edge(_ref("host", parent) if parent else self.root, "contains", _ref("host", name), "structural")

    def prioritize(self):
        """Score every host so agents work the most promising assets first: hot >= 8, warm >= 4, else cold.

        Chain involvement (+3): a host with an endpoint that sources or receives an ENABLES hop is
        where a multi-step attack path touches the target, so it outranks an isolated live host.
        """
        kids: dict[str, list] = {}
        chain_hosts: set[str] = set()  # hosts that source or receive a chain hop (see graph_infer R2)
        for (src, rel, dst), edge in self.edges.items():
            kids.setdefault(src, []).append((rel, dst))
            if rel in graph_infer.ENABLES and ont.edge_usable(edge):  # a human-rejected hop must not keep boosting its hosts
                chain_hosts.update(h for h in (graph_infer.endpoint_host(src), graph_infer.endpoint_host(dst)) if h)
        for ref, n in self.nodes.items():
            if n["kind"] != "host":
                continue
            m, out = n["metadata"], kids.get(ref, [])
            cves = [self.nodes[d]["metadata"].get("score") or 0 for r, d in out if r == "affected_by" and d.startswith("cve:")]
            ports = [d for r, d in out if r == "exposes" and not d.endswith((":80", ":443"))]
            score = (3 * bool(m.get("live")) + 3 * ("interesting-name" in str(m.get("flags")))
                     + (3 if max(cves, default=0) >= 9 else 2 if max(cves, default=0) >= 7 else 0) + min(len(ports), 3)
                     + 2 * bool(re.search(r"(^|[.-])(staging|stage|dev|test|qa|uat|admin|internal|api|sso|auth|vpn|jenkins|git)([.-]|$)", n["key"]))
                     + 2 * any(r == "has_observation" for r, _ in out) + 4 * any(r in ("targeted_by", "confirmed_by") for r, _ in out) + 4 * any(r == "takeover_candidate" for r, _ in out) + 3 * (n["key"] in chain_hosts)
                     + 2 * (m.get("status") in (401, 403)) - 3 * (m.get("live") is False))
            n["metadata"] = {"tier": "hot" if score >= 8 else "warm" if score >= 4 else "cold", "tier_score": score, **m}

    def orphans_to_root(self):
        """Give every node without a lineage parent a structural `contains` edge from the root."""
        # Only lineage-eligible edges count as "has a parent": a directional fact such as
        # field -SATISFIES-> endpoint must not stop a node from getting its root fallback edge.
        has_in = {d for (_s, r, d) in self.edges if ont.is_lineage(r)}
        for ref, n in self.nodes.items():
            if ref != self.root and ref not in has_in:
                self.edge(self.root, "contains", ref, "structural")


def _jsonl(path: Path):
    if path.is_file():
        with path.open(encoding="utf-8", errors="replace") as source:
            for line in source:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    yield row


def _lines(path: Path):
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip() and not line.startswith("#"):
                yield line.strip()


SENSITIVE_FIELD = re.compile(r"(?i)(?:pass(?:word)?|token|secret|api.?key|authorization|cookie|credential|session|private.?key|email|phone|request.?body|response.?body|payload|^body$|^value$)")


def _safe_record(value, depth=0):
    if depth > 3:
        return "[nested data omitted]"
    if isinstance(value, dict):
        safe, redacted = {}, []
        for key, item in list(value.items())[:32]:
            name = str(key)[:80]
            if SENSITIVE_FIELD.search(name):
                redacted.append(name)
            else:
                safe[name] = _safe_record(item, depth + 1)
        if redacted:
            safe["redacted_fields"] = redacted[:20]
        return safe
    if isinstance(value, list):
        safe = [_safe_record(item, depth + 1) for item in value[:20]]
        if len(value) > 20:
            safe.append(f"[{len(value) - 20} additional values omitted]")
        return safe
    if isinstance(value, str):
        return _safe_text(value)[:300]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return _safe_text(value)[:300]


def _bounded_safe_record(value):
    data = _safe_record(value)
    while len(json.dumps(data, ensure_ascii=True, default=str)) > 2000 and isinstance(data, dict) and data:
        data.pop("_truncated", None)
        data.pop(next(reversed(data)))
        data["_truncated"] = True
    return data


def _record_node(g: _Graph, relative: str, index: int, row: dict, source_line=None):
    raw = json.dumps({str(k): v for k, v in row.items()}, sort_keys=True, ensure_ascii=True, default=str)
    key = hashlib.sha1(f"{relative}:{index}:{raw}".encode()).hexdigest()
    data = _bounded_safe_record(row)
    preferred = next((data.get(name) for name in ("host", "hostname", "identifier", "domain", "url", "path", "ip", "cve")
                      if isinstance(data.get(name), (str, int)) and str(data.get(name))), "record")
    label = _safe_text(f"{relative}:{source_line or f'#record={index}'} · {preferred}")[:300]
    location = f"recon/{relative}:{source_line}" if source_line else f"recon/{relative}#record={index}"
    ref = g.node(_ref("recon_record", key), "recon_record", key, label, "observed", relative,
                 source_file=relative, record_index=index, source_line=source_line,
                 source_index=index if source_line is None else None,
                 record_fields=sorted(str(k)[:80] for k in row)[:32],
                 record_data=data)
    host_value = next((row.get(name) for name in ("host", "hostname", "identifier", "domain") if row.get(name)), None)
    if host := norm_host(host_value):
        g.edge(ref, "documents_host", g.host(host, relative), evidence=location,
               reason="Structured recon record contains an explicit host field")
    elif isinstance(row.get("url"), str):
        try:
            host = norm_host(urlsplit(row["url"]).hostname)
        except ValueError:
            host = None
        if host:
            g.edge(ref, "url_host", g.host(host, relative), evidence=location,
                   reason="Host parsed from the record's URL field")


def _record_text_node(g: _Graph, relative: str, index: int, value: str):
    safe = _safe_text(value.strip())[:500]
    if not safe:
        return
    key = hashlib.sha1(f"{relative}:{index}:{value}".encode()).hexdigest()
    ref = g.node(_ref("recon_record", key), "recon_record", key,
                 f"{relative}:{index} · {safe[:180]}", "observed", relative,
                 source_file=relative, record_index=index, source_line=index, record_data={"text": safe})
    for host in dict.fromkeys(norm_host(item) for item in HOST_IN_TEXT.findall(safe.lower())):
        if host:
            g.edge(ref, "mentions_host", g.host(host, relative), "inferred",
                   evidence=f"recon/{relative}:{index}",
                   reason="Hostname pattern matched in unstructured recon text", confidence="low")


def _ingest_generic_json_records(g: _Graph, recon: Path):
    record_counts = {}
    specialized = {
        "discovery/subdomains.jsonl", "liveness/live_hosts.jsonl", "dossier.json",
        "historical/urls.jsonl", "js_miner/endpoints.jsonl", "js_miner/secrets.jsonl",
    }
    for path in sorted(recon.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(recon).as_posix()
        suffix = path.suffix.lower()
        if relative in specialized or relative.startswith("portal-") or path.name.startswith("GRAPH.") or ".generated." in path.name:
            continue
        if path.stat().st_size > MAX_GENERIC_FILE_BYTES:
            continue  # shortcut: large unstructured files stay source artifacts; add paged row nodes when opened in the portal.
        if suffix in {".jsonl", ".ndjson"}:
            count = 0
            with path.open(encoding="utf-8", errors="replace") as source:
                for line_number, line in enumerate(source, 1):
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(row, dict):
                        _record_node(g, relative, line_number, row, source_line=line_number)
                        count += 1
            record_counts[relative] = count
            continue
        if suffix == ".json":
            try:
                payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            except (OSError, json.JSONDecodeError):
                continue
            entries = payload if isinstance(payload, list) else [payload]
            count = 0
            for index, row in enumerate(entries, 1):
                if isinstance(row, dict):
                    _record_node(g, relative, index, row)
                    count += 1
            record_counts[relative] = count
        elif suffix in {".csv", ".tsv"}:
            count = 0
            with path.open(encoding="utf-8", errors="replace", newline="") as source:
                rows = csv.DictReader(source, delimiter="\t" if suffix == ".tsv" else ",")
                for index, row in enumerate(rows, 1):
                    _record_node(g, relative, index, row, source_line=rows.line_num)
                    count += 1
            record_counts[relative] = count
        elif suffix in {".txt", ".md", ".headers", ".hdr", ".meta", ".status", ".err"}:
            if relative.startswith("historical/") or relative.startswith("js/") and path.name in {"js.txt", "inline_scripts.txt", "inline_unescaped.txt"} or relative.startswith("takeover_evidence/") and ".body." in path.name:
                continue
            count = 0
            with path.open(encoding="utf-8", errors="replace") as source:
                for index, line in enumerate(source, 1):
                    if not line.strip():
                        continue
                    _record_text_node(g, relative, index, line)
                    count += 1
            record_counts[relative] = count
    return record_counts


def _ingest_files(g: _Graph, recon: Path):
    """Files adapter: recon/ artifacts (discovery, liveness, ports, URLs, vulns, generic JSON/CSV) -> nodes and edges.

    Registered as the builtin adapter "files" (run first, so portal rows can attach to its hosts).
    Missing files/dirs are simply skipped, so an empty or partial recon/ tree yields an empty contribution.
    """
    for row in _jsonl(recon / "discovery/subdomains.jsonl"):
        if h := norm_host(row.get("value")):
            g.host(h, "discovery", discovered_by=row.get("sources"))
    for row in _jsonl(recon / "liveness/live_hosts.jsonl"):
        if not (h := norm_host(row.get("identifier"))):
            continue
        hr = g.host(h, "liveness", live=row.get("live"), checked_at=row.get("checked_at"), flags=row.get("flags"))
        for ip in row.get("ips") or []:
            g.edge(hr, "resolves_to", g.node(_ref("ip", ip), "ip", ip, ip, "observed", "liveness"))
        for c in row.get("cname") or []:
            if ch := norm_host(c):
                g.edge(hr, "cname_to", g.node(_ref("host", ch), "host", ch, ch, "observed", "liveness"))
        for t in row.get("tech") or []:
            g.edge(hr, "runs", g.node(_ref("tech", t.lower()), "tech", t.lower(), t, "observed", "liveness"))
    # dossier.json: list of per-host dossiers (ports, cves, tls)
    dossier = recon / "dossier.json"
    try:
        entries = json.loads(dossier.read_text(encoding="utf-8")) if dossier.is_file() else []
    except json.JSONDecodeError:
        entries = []
    for d in entries if isinstance(entries, list) else []:
        if not (h := norm_host(d.get("host"))):
            continue
        hr = g.host(h, "dossier", status=d.get("status"), title=d.get("title"), server=d.get("server"), flags=",".join(d.get("flags") or []), live=d.get("live"),
                    tls_issuer=(d.get("tls") or {}).get("issuer"), tls_expired=(d.get("tls") or {}).get("expired"))
        for ip in d.get("ips") or []:
            g.edge(hr, "resolves_to", g.node(_ref("ip", ip), "ip", ip, ip, "observed", "dossier"))
        for t in d.get("tech") or []:
            g.edge(hr, "runs", g.node(_ref("tech", t.lower()), "tech", t.lower(), t, "observed", "dossier"))
        for p in d.get("ports") or []:
            g.edge(hr, "exposes", g.node(_ref("port", f"{h}:{p['port']}"), "port", f"{h}:{p['port']}", f"{h}:{p['port']}", "observed", "dossier",
                                          web=p.get("web")))
        cves = sorted(d.get("cves") or [], key=lambda c: -(c.get("score") or 0) if isinstance(c, dict) else 0)
        g.nodes[hr]["metadata"]["cve_total"] = len(cves)
        for cve in cves[:CVE_CAP]:  # full list stays in dossier.json
            cid = (cve if isinstance(cve, str) else cve.get("cve") or cve.get("id") or "").upper()
            if CVE_RE.fullmatch(cid):
                m = {} if isinstance(cve, str) else {k: cve.get(k) for k in ("severity", "score", "product", "version", "cwe", "verified", "poc_url", "nvd_url")}
                g.edge(hr, "affected_by", g.node(_ref("cve", cid), "cve", cid, cid, "inferred", "dossier", **m), "inferred")
    for path in sorted((recon / "exposure").glob("takeover_candidates*.jsonl")):
        for row in _jsonl(path):
            if h := norm_host(row.get("hostname")):
                t = g.node(_ref("takeover", h), "takeover", h, f"takeover candidate: {h} -> {row.get('cname_target')}", "inferred", f"exposure/{path.name}",
                           target_service=row.get("target_service"), dangling=row.get("dangling"), claimability=str(row.get("claimability"))[:80], rank=row.get("rank"))
                g.edge(g.host(h, "exposure"), "takeover_candidate", t, "inferred", f"exposure/{path.name}")
    # flat text outputs
    for line in _lines(recon / "dns/resolved.txt"):
        host, _, ips = line.partition(" ")
        if h := norm_host(host):
            for ip in filter(None, re.split(r"[,\s]+", ips)):
                g.edge(g.host(h, "dns"), "resolves_to", g.node(_ref("ip", ip), "ip", ip, ip, "observed", "dns"))
    for line in _lines(recon / "ports/ports.txt"):
        host, _, port = line.rpartition(":")
        if (h := norm_host(host)) and port.isdigit():
            g.edge(g.host(h, "ports"), "exposes", g.node(_ref("port", f"{h}:{port}"), "port", f"{h}:{port}", f"{h}:{port}", "observed", "ports"))
    for line in _lines(recon / "tech/tech.txt"):
        host, _, techs = line.partition(":")
        if h := norm_host(host):
            hr = g.host(h, "tech")
            for t in (x.strip() for x in techs.split(",")):
                if t:
                    g.edge(hr, "runs", g.node(_ref("tech", t.lower()), "tech", t.lower(), t, "observed", "tech"))
    for rel_file in ("vulns/cves.txt", "vulns/nuclei.txt", "vulns/bypass.txt"):
        for line in _lines(recon / rel_file):
            hosts = [h for t in line.split() if (h := norm_host(t))]
            cves = CVE_RE.findall(line)
            if hosts and cves:
                for c in cves:
                    g.edge(g.host(hosts[0], "vulns"), "affected_by", g.node(_ref("cve", c.upper()), "cve", c.upper(), c.upper(), "inferred", rel_file), "inferred", rel_file)
            elif hosts:  # non-CVE lead: keep it as a node so it is traversable
                lead = g.node(_ref("vuln", hashlib.sha1(line.encode()).hexdigest()[:12]), "vuln", line[:80], line[:200], "observed", rel_file)
                g.edge(g.host(hosts[0], "vulns"), "has_lead", lead, "observed", rel_file)
    # historical URLs: aggregate only (see module docstring)
    counts: dict[str, list] = {}
    for row in _jsonl(recon / "historical/urls.jsonl"):
        if h := norm_host(row.get("identifier")):
            counts.setdefault(h, []).append(row.get("path"))
    for h, paths in counts.items():
        g.host(h, "historical", url_count=len(paths), url_sample=paths[:URL_SAMPLE])
    # js_miner: bundle -> endpoints / secrets (secret VALUES never stored)
    for row in _jsonl(recon / "js_miner/endpoints.jsonl"):
        h = norm_host(row.get("host"))
        if not h or not row.get("path"):
            continue
        hr = g.host(h, "js_miner")
        ep = g.node(_ref("endpoint", f"{row.get('method', 'GET')} {h}{row['path']}"), "endpoint", f"{h}{row['path']}", f"{row.get('method', 'GET')} {h}{row['path']}",
                    "observed", "js_miner", notes=row.get("notes"), source_file=row.get("source_file"))
        g.edge(hr, "serves", ep)
        if row.get("source_file"):
            b = g.node(_ref("js_bundle", row["source_file"]), "js_bundle", row["source_file"], row["source_file"], "observed", "js_miner")
            g.edge(hr, "hosts", b)
            g.edge(b, "references", ep)
    for row in _jsonl(recon / "js_miner/secrets.jsonl"):
        src = row.get("source_file") or row.get("bundle_url")
        if not src:
            continue
        digest = hashlib.sha256(str(row.get("value") or row.get("excerpt_redacted") or "").encode()).hexdigest()[:12]
        b = g.node(_ref("js_bundle", src), "js_bundle", src, src, "observed", "js_miner")
        g.edge(b, "leaks", g.node(_ref("secret", f"{src}#{digest}"), "secret", f"{src}#{digest}", f"{row.get('kind', 'secret')} in {src}", "observed", "js_miner",
                                   secret_kind=row.get("kind"), classification=row.get("classification"), value_sha256_12=digest))
        if bh := norm_host(src):
            g.edge(g.host(bh, "js_miner"), "hosts", b)

    actions = recon / "NEXT_ACTIONS.generated.md"
    if actions.is_file():
        for i, line in enumerate(_lines(actions), 1):
            text = re.sub(r"^[-*#\d.\s]+", "", line).strip()
            if len(text) < 12:
                continue
            key = hashlib.sha1(text.encode()).hexdigest()[:16]
            action_ref = g.node(_ref("next_action", key), "next_action", key, text[:300], "observed", "next_actions",
                                action=text[:1000], status="recommended", source_file="recon/NEXT_ACTIONS.generated.md",
                                line=i, owner="agent", origin="generated")
            hosts = dict.fromkeys(h for value in HOST_IN_TEXT.findall(text.lower()) if (h := norm_host(value)) and _ref("host", h) in g.nodes)
            for host in hosts:
                g.edge(_ref("host", host), "recommends", action_ref, "inferred", f"recon/NEXT_ACTIONS.generated.md:{i}",
                       reason="Host name appears in generated recommendation", confidence="low")
            if not hosts:
                g.edge(g.root, "contains", action_ref, "structural")

    source_record_counts = _ingest_generic_json_records(g, recon)

    generated = {"GRAPH.generated.jsonl", "GRAPH.generated.md", "GRAPH.graphify.json",
                 "RECON_INDEX.generated.md", "pipeline-status.generated.md"}
    source_nodes = {}
    collections = {}
    for node_ref, node in g.nodes.items():
        source_file = node["metadata"].get("source_file")
        if source_file:
            relative_source = str(source_file).replace("\\", "/").removeprefix("recon/")
            source_nodes.setdefault(relative_source, []).append(node_ref)
    for path in sorted(recon.rglob("*")):
        if not path.is_file() or path.is_symlink() or path.name in generated or path.name.startswith("portal-") and path.name.endswith(".generated.jsonl"):
            continue
        relative = path.relative_to(recon).as_posix()
        stat = path.stat()
        collection_path = path.parent.relative_to(recon).as_posix()
        parent_ref = g.root
        if collection_path != ".":
            parts, prefix = collection_path.split("/"), ""
            for part in parts:
                prefix = f"{prefix}/{part}" if prefix else part
                collection_ref = g.node(_ref("collection", prefix), "collection", prefix, prefix,
                                        "observed", "workspace", source_path=f"recon/{prefix}")
                collections[prefix] = collection_ref
                g.edge(parent_ref, "contains", collection_ref, "structural")
                parent_ref = collection_ref
        digest = None
        if stat.st_size <= 5 * 1024 * 1024:
            h = hashlib.sha256()
            with path.open("rb") as source:
                for chunk in iter(lambda: source.read(65536), b""):
                    h.update(chunk)
            digest = h.hexdigest()
        artifact_ref = g.node(_ref("source_artifact", relative), "source_artifact", relative,
                              relative, "observed", "workspace", source_path=f"recon/{relative}",
                              extension=path.suffix.lower(), size_bytes=stat.st_size,
                              modified_at=stat.st_mtime, sha256=digest,
                              record_count=source_record_counts.get(relative),
                              record_coverage="row_nodes" if relative in source_record_counts else "artifact_or_typed_nodes")
        g.edge(parent_ref, "contains", artifact_ref, "structural")
        for node_ref in source_nodes.get(relative, ()):
            g.edge(artifact_ref, "supports", node_ref, evidence=f"recon/{relative}",
                   reason="Graph node names this exact source artifact")
    for node_ref, node in list(g.nodes.items()):
        for source in node["sources"]:
            if source in {"", "portal", "program", "workspace", "learning_ledger"}:
                continue
            exact = source.removeprefix("recon/")
            source_ref = _ref("source_artifact", exact) if "/" in exact or "." in exact else None
            parent_ref = _ref("collection", exact)
            if source_ref in g.nodes:
                g.edge(source_ref, "supports", node_ref, evidence=f"recon/{exact}",
                       reason="Graph node provenance names this source")
            elif parent_ref in g.nodes:
                g.edge(parent_ref, "organizes", node_ref, "structural")

_RECON_ENDPOINT = re.compile(r"^(?:(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+)?(?:https?://([^/\s?#]+))?(/[^\s?#]*)?", re.I)


def _link_recon_signal(g: _Graph, r: ReconEntry, record_ref: str, hosts_in, endpoints_by_key: dict) -> None:
    """Resolve one ReconEntry signal (technology / endpoint / unclassified parameter / credential / other) to the
    hunt entity it is about, then connect it with a typed edge instead of leaving it on its bookkeeping node.

    Why: the old graph hung every such entry on its own `recon_entry` node through `identifies`, so
    `technology:nginx` and an endpoint value `/api/v1/admin` never reached a host, a chain or `tech:nginx`
    (the node asset probes create). Recon is where every hunt starts, so these signals must join the graph.
    What:
    - technology: the `tech:<name>` node (same entity as asset/liveness technologies) and
      `host -runs-> tech` for each host the entry's notes/source name;
    - endpoint: parsed as `[METHOD] [https://host]/path`; the host is the URL's, else one the notes/source
      name. With a known host it becomes `endpoint:METHOD host/path` (the same key the portal Endpoint rows use;
      an existing endpoint of that host+path is reused when the method is omitted and unambiguous, else GET is
      assumed and flagged `method_assumed`) and `host -serves-> endpoint`;
    - parameter / credential / other: the node kind the category always had, plus `OBSERVED_ON` to each named host.
    Every link is `inferred` (the entry says nothing structured about the host), cites the entry, and is
    capped by the core. Edge cases: no host can be resolved -> the signal keeps its legacy node, gets NO
    semantic edge, and therefore shows up in the unlinked-node queue (honest, never faked); at most 3 hosts per
    entry; the credential value never appears in any prop (only the node key it always had).
    The `identifies` provenance edge from the entry to its node is always emitted.
    `endpoints_by_key` maps `host+path` -> [endpoint refs] and is built ONCE per rebuild by the caller (a
    per-entry scan of `g.nodes` was O(entries x nodes): minutes on a 4k-entry program); this function adds the
    endpoints it creates so later entries of the same shape reuse them.
    """
    evidence = f"portal:recon_entry:{r.id}"
    named = hosts_in(f"{r.notes} {r.source}")[:3]
    value = str(r.value or "").strip()
    common = dict(rule="recon_entry_host@1", reason="Recon entry notes or source name this host",
                  confidence=0.5, confidence_reason="host taken from free-text notes, not a structured field")
    if r.category == "technology":
        name = value.lower()
        target = g.node(_ref("tech", name), "tech", name, value, "observed", "portal", recon_source=r.source)
        for host in named:
            g.edge(host, "runs", target, "inferred", evidence, **common)
    elif r.category == "endpoint":
        parsed = _RECON_ENDPOINT.match(value)
        method, url_host, path = (parsed.group(1), parsed.group(2), parsed.group(3)) if parsed else (None, None, None)
        host_ref = g.known_host(url_host) if url_host else None
        if host_ref is None and named:
            host_ref = named[0]
        if path and host_ref:
            host = g.nodes[host_ref]["key"]
            method = (method or "").upper()
            assumed = not method
            if assumed:  # no method given: reuse the one existing endpoint of this host+path, else assume GET
                same = endpoints_by_key.get(f"{host}{path}", [])
                method = same[0].partition(":")[2].partition(" ")[0] if len(same) == 1 else "GET"
                assumed = len(same) != 1
            ref = _ref("endpoint", f"{method} {host}{path}")
            target = g.node(ref, "endpoint", f"{host}{path}", f"{method} {host}{path}", "observed", "portal",
                            **({"method_assumed": True} if assumed and ref not in g.nodes else {}))
            if target not in endpoints_by_key.setdefault(f"{host}{path}", []):
                endpoints_by_key[f"{host}{path}"].append(target)
            g.edge(host_ref, "serves", target, "inferred", evidence, **{**common, "reason": "Recon endpoint entry resolved to this host"})
        else:
            target = g.node(_ref("endpoint", value), "endpoint", value, value, "observed", "portal", recon_source=r.source)
    else:
        target = g.node(_ref(r.category, value), r.category, value, value, "observed", "portal", recon_source=r.source)
        for host in named:
            g.edge(target, "OBSERVED_ON", host, "inferred", evidence, **common)
    g.edge(record_ref, "identifies", target, evidence=evidence,
           reason="Recon record explicitly supplies this category and value")


def _ingest_db(g: _Graph, program: Program):
    """Portal DB adapter: assets, recon entries, endpoints, observations, hypotheses, findings,
    identities, artifacts, webhooks, pipeline jobs and the learning ledger -> nodes and edges.

    Registered as the builtin adapter "portal". Human edge replay and review marking are NOT done
    here any more: they need every adapter's nodes to exist first, so `rebuild_graph` runs
    `replay_human` and `_apply_reviews` after all ingest. This function still creates the
    `relationship` ledger nodes for reviewed edges (provenance of the review itself).
    ReconEntry rows with category `parameter` whose value classifies via `ont.field_key` (`userUuid`)
    target the shared `data_field:<key>` node (the `identifies` edge is kept); unclassifiable names stay
    plain `parameter` nodes as before.
    Its last step is `_ingest_typed_links` (technique/outcome/identity/coverage/callback facts), fed
    with the row maps collected while loading each table.
    """
    jobs = {}
    for job in PipelineJob.query.filter_by(program_id=program.id).all():
        if job.run_id:
            jobs[job.run_id] = _ref("pipeline_job", job.id)

    def link_pipeline(provenance, target_ref, evidence, field):
        match = re.match(r"^pipeline:([^:]+):", str(provenance or ""))
        job_ref = jobs.get(match.group(1)) if match else None
        if job_ref:
            g.edge(job_ref, "produced", target_ref, evidence=evidence,
                   reason=f"{field} explicitly records pipeline run {match.group(1)}")

    assets = {}
    for a in Asset.query.filter_by(program_id=program.id).all():
        h = norm_host(a.identifier)
        if h:
            ref = g.host(h, "portal", live=a.live, status=a.last_status_code, title=a.last_title, env=a.environment, asset_id=a.id)
        else:
            ref = g.node(_ref("asset", a.identifier), "asset", a.identifier, a.identifier, "observed", "portal", asset_id=a.id, asset_kind=a.kind)
        assets[a.id] = ref
        screenshot = a.probe.get("screenshot") if isinstance(a.probe, dict) else None
        match = re.match(r"^pipelines/([^/]+)/", str(screenshot or ""))
        if match:
            link_pipeline(f"pipeline:{match.group(1)}:asset_probe", ref,
                          f"portal:asset:{a.id}", "probe screenshot path")
        for t in json.loads(a.technologies_json or "[]"):
            g.edge(ref, "runs", g.node(_ref("tech", t.lower()), "tech", t.lower(), t, "observed", "portal"))
    def hosts_in(text):
        """Refs of hosts ALREADY in the graph that `text` names (never invents a host from prose)."""
        return [_ref("host", h) for h in dict.fromkeys(HOST_IN_TEXT.findall((text or "").lower())) if _ref("host", h) in g.nodes]

    signals = []  # (ReconEntry, record_ref): categories resolved AFTER endpoints exist, see `_link_recon_signal`
    for r in ReconEntry.query.filter_by(program_id=program.id).all():
        record_ref = g.node(_ref("recon_entry", r.id), "recon_entry", r.id,
                            f"{r.category}: {r.value}", "observed", "portal",
                            category=r.category, value=r.value, notes=r.notes, recon_source=r.source,
                            created_at=r.created_at)
        if r.category in ("subdomain", "domain") and (h := norm_host(r.value)):
            target_ref = g.host(h, "portal", recon_source=r.source)
        elif r.category == "ip":
            target_ref = g.node(_ref("ip", r.value), "ip", r.value, r.value, "observed", "portal")
        elif r.category == "parameter" and (field_ref := graph_ingest.field_node(g, r.value, "portal", recon_source=r.source)):
            target_ref = field_ref  # a parameter that classifies (userUuid) joins the shared data_field entity
        else:
            signals.append((r, record_ref))  # technology / endpoint / credential / other / unclassified parameter
            link_pipeline(r.source, record_ref, f"portal:recon_entry:{r.id}", "source")
            continue
        g.edge(record_ref, "identifies", target_ref, evidence=f"portal:recon_entry:{r.id}",
               reason="Recon record explicitly supplies this category and value")
        link_pipeline(r.source, record_ref, f"portal:recon_entry:{r.id}", "source")
    endpoints, per_asset = {}, {}
    for e in Endpoint.query.join(Asset).filter(Asset.program_id == program.id).order_by(Endpoint.id).yield_per(1000):
        parent = assets.get(e.asset_id)
        if not parent:
            continue
        per_asset[parent] = per_asset.get(parent, 0) + 1
        ep = g.node(_ref("endpoint", f"{e.method} {g.nodes[parent]['key']}{e.path}"), "endpoint", f"{g.nodes[parent]['key']}{e.path}",
                    f"{e.method} {g.nodes[parent]['key']}{e.path}", "observed", "portal", status=e.status_code,
                    auth_required=e.auth_required, discovered_by=e.discovered_by, checked_at=e.checked_at)
        g.edge(parent, "serves", ep, evidence=f"portal:endpoint:{e.id}", reason="Endpoint belongs to this asset")
        link_pipeline(e.discovered_by, ep, f"portal:endpoint:{e.id}", "discovered_by")
        endpoints[e.id] = ep
    for parent, n in per_asset.items():
        g.nodes[parent]["metadata"]["endpoint_count"] = n

    endpoints_by_key: dict[str, list] = {}
    if signals:  # one O(nodes) pass, only when there is something to resolve
        for node in g.nodes.values():
            if node["kind"] == "endpoint":
                endpoints_by_key.setdefault(node["key"], []).append(node["ref"])
    for r, record_ref in signals:
        _link_recon_signal(g, r, record_ref, hosts_in, endpoints_by_key)

    obs = {}
    for o in Observation.query.filter_by(program_id=program.id).all():
        ref = g.node(_ref("observation", o.id), "observation", o.id, o.title, "observed", "portal", status=o.status, priority=o.priority,
                     confidence=o.confidence, category=o.category, summary=o.summary, rationale=o.rationale,
                     producer=o.agent, source_tool=o.source_tool, created_at=o.created_at)
        obs[o.id] = ref
        for h in hosts_in(f"{o.title} {o.summary}") or [g.root]:
            inferred = h != g.root
            g.edge(h, "has_observation", ref, "inferred" if inferred else "structural",
                   f"portal:observation:{o.id}:text" if inferred else None,
                   reason="Hostname mentioned in observation text" if inferred else None,
                   producer=o.agent, confidence=o.confidence)
        for c in CVE_RE.findall(f"{o.title} {o.summary}"):
            g.edge(ref, "references", g.node(_ref("cve", c.upper()), "cve", c.upper(), c.upper(), "inferred", "observation"), "inferred")
    hyps, hyp_rows = {}, {}
    for h in Hypothesis.query.filter_by(program_id=program.id).all():
        hyp_rows[h.id] = h
        ref = g.node(_ref("hypothesis", h.id), "hypothesis", h.id, h.title, "observed", "portal", status=h.status,
                     cwe=h.cwe, severity_hint=h.severity_hint, attack_path=h.attack_path,
                     impact_hypothesis=h.impact_hypothesis, producer=h.agent, confidence=h.confidence, created_at=h.created_at)
        hyps[h.id] = ref
        parents = [obs[h.observation_id]] if h.observation_id in obs else []
        if h.endpoint_id in endpoints:
            parents.append(endpoints[h.endpoint_id])
        elif h.asset_id in assets:
            parents.append(assets[h.asset_id])
        for p in parents or [g.root]:
            g.edge(p, "suggests" if p in obs.values() else "targeted_by", ref,
                   evidence=f"portal:hypothesis:{h.id}", producer=h.agent,
                   reason="Explicit observation, endpoint, or asset reference on hypothesis")
    findings, finding_rows = {}, {}
    for f in Finding.query.filter_by(program_id=program.id).all():
        ref = g.node(_ref("finding", f.id), "finding", f.id, f.title, "observed", "portal", severity=f.severity, status=f.status,
                     lifecycle=f.lifecycle_state, cwe=f.cwe, report_path=f.report_path)
        findings[f.id], finding_rows[f.id] = ref, f
        parents = [hyps[f.hypothesis_id]] if f.hypothesis_id in hyps else []
        if f.endpoint_id in endpoints:
            parents.append(endpoints[f.endpoint_id])
        elif f.asset_id in assets:
            parents.append(assets[f.asset_id])
        inferred_hosts = hosts_in(f"{f.target} {f.title}")[:1] if not parents else []
        parents = parents or inferred_hosts or [g.root]
        for p in parents:
            inferred = p in inferred_hosts
            g.edge(p, "confirmed_by" if p in hyps.values() else "affected_by", ref,
                   "inferred" if inferred else "observed" if p != g.root else "structural",
                   f"portal:finding:{f.id}:text" if inferred else f"portal:finding:{f.id}" if p != g.root else None,
                   reason="Hostname mentioned in finding target/title" if inferred else "Explicit finding relationship" if p != g.root else None,
                   producer=f.agent, confidence=f.confidence)

    finding_ids = set(findings)
    identities, sessions = {}, []  # label -> (identity_ref, login_host, id, created_at); (identity_ref, session.id, base_url, captured_at)
    for identity in Identity.query.filter_by(program_id=program.id).all():
        try:
            login_host = norm_host(urlsplit(identity.login_url or "").hostname)
        except ValueError:
            login_host = None
        identity_ref = g.node(_ref("identity", identity.id), "identity", identity.id, identity.label,
                              "observed", "portal", provider=identity.email_provider,
                              oauth_provider=identity.oauth_provider, status=identity.status,
                              created_by=identity.created_by, email_present=bool(identity.email_address),
                              creation_reason=identity.notes, login_host=login_host,
                              phone_present=bool(identity.phone), created_at=identity.created_at,
                              updated_at=identity.updated_at)
        g.edge(g.root, "contains", identity_ref, "structural")
        identities.setdefault(identity.label, (identity_ref, login_host, identity.id, identity.created_at))
        for session in AuthSession.query.filter_by(program_id=program.id, label=identity.label).all():
            session_ref = g.node(_ref("auth_session", session.id), "auth_session", session.id,
                                 f"{session.label} ({session.auth_type})", "observed", "portal",
                                 status=session.status, captured_by=session.captured_by, session_source=session.source,
                                 captured_at=session.captured_at, expires_at=session.expires_at)
            g.edge(identity_ref, "has_session", session_ref, evidence=f"portal:auth_session:{session.id}",
                   reason="Session shares the program-scoped identity label", producer=session.captured_by)
            sessions.append((identity_ref, session.id, session.base_url, session.captured_at))

    for artifact in Artifact.query.filter_by(program_id=program.id).all():
        artifact_ref = g.node(_ref("artifact", artifact.id), "artifact", artifact.id, artifact.original_name,
                              "observed", "portal", filename=artifact.filename, media_type=artifact.media_type,
                              source_tool=artifact.source_tool, sha256=artifact.sha256, uploaded_at=artifact.uploaded_at)
        links = (("finding", artifact.finding_id), ("hypothesis", artifact.hypothesis_id), ("observation", artifact.observation_id))
        linked = False
        for kind, row_id in links:
            if row_id is not None:
                g.edge(_ref(kind, row_id), "supported_by", artifact_ref,
                       evidence=f"portal:artifact:{artifact.id}",
                       reason=f"Artifact foreign key references {kind} {row_id}", producer=artifact.source_tool)
                linked = True
        if not linked:
            g.edge(g.root, "contains", artifact_ref, "structural")

    callbacks = []  # (callback_ref, callback.id, source_ip, hook_ref, hook.finding_id, received_at)
    for hook in ProgramWebhook.query.filter_by(program_id=program.id).all():
        try:
            endpoint_host = norm_host(urlsplit(hook.webhook_url or "").hostname)
        except ValueError:
            endpoint_host = None
        hook_ref = g.node(_ref("webhook", hook.id), "webhook", hook.id,
                          hook.label or f"{hook.purpose} webhook #{hook.id}", "observed", "portal",
                          purpose=hook.purpose, status=hook.status, created_by=hook.created_by,
                          callback_count=hook.callback_count, last_callback_at=hook.last_callback_at,
                          endpoint_host=endpoint_host, token_present=bool(hook.webhook_token), created_at=hook.created_at)
        if hook.finding_id in finding_ids:
            g.edge(_ref("finding", hook.finding_id), "uses_webhook", hook_ref,
                   evidence=f"portal:webhook:{hook.id}", reason="Webhook is explicitly attached to finding",
                   producer=hook.created_by)
        else:
            g.edge(g.root, "contains", hook_ref, "structural")
        for callback in (WebhookCallback.query.filter_by(webhook_id=hook.id)
                         .order_by(WebhookCallback.received_at.desc()).yield_per(500)):
            callback_ref = g.node(_ref("webhook_callback", callback.id), "webhook_callback", callback.id,
                                  f"{callback.callback_type} {callback.method or 'callback'} #{callback.id}",
                                  "observed", "portal", callback_type=callback.callback_type,
                                  method=callback.method, source_ip=callback.source_ip,
                                  received_at=callback.received_at)
            g.edge(hook_ref, "received", callback_ref, evidence=f"portal:webhook_callback:{callback.id}",
                   reason="Callback foreign key references webhook", producer="webhook.site")
            callbacks.append((callback_ref, callback.id, callback.source_ip, hook_ref, hook.finding_id, callback.received_at))

    for job in PipelineJob.query.filter_by(program_id=program.id).order_by(PipelineJob.started_at.desc()).yield_per(500):
        job_ref = g.node(_ref("pipeline_job", job.id), "pipeline_job", job.id,
                         f"{job.stage or 'pipeline'} #{job.id}: {job.status}", "observed", "portal",
                         status=job.status, stage=job.stage, triggered_by=job.triggered_by,
                         summary=job.summary, run_id=job.run_id, started_at=job.started_at, finished_at=job.finished_at,
                         state_seq=job.state_seq)
        g.edge(g.root, "contains", job_ref, "structural")
        for stage, info in (job.to_dict().get("artifact_manifest") or {}).items():
            if not isinstance(info, dict) or not info.get("path"):
                continue
            # Store only a run-relative display path; manifest paths may be absolute local paths.
            filename = Path(str(info["path"])).name
            relative_path = f"pipelines/{job.run_id}/{filename}" if job.run_id and filename else filename
            artifact_ref = g.node(_ref("pipeline_artifact", f"{job.id}:{stage}"),
                                  "pipeline_artifact", f"{job.id}:{stage}", relative_path,
                                  "observed", "pipeline_manifest", stage=stage,
                                  path=relative_path, sha256=info.get("sha256"),
                                  count=info.get("count"), status=info.get("status"),
                                  completed_at=info.get("completed_at"))
            g.edge(job_ref, "generated", artifact_ref,
                   evidence=f"portal:pipeline_job:{job.id}",
                   reason=f"Pipeline job manifest records the {stage} output")

    for event in (HuntLearningEvent.query.filter_by(program_id=program.id)
                  .order_by(HuntLearningEvent.created_at.asc(), HuntLearningEvent.id.asc()).yield_per(500)):
        event_ref = g.node(_ref("learning_event", event.id), "learning_event", event.id,
                           f"{event.event_type}: {event.subject_label or event.outcome or event.id}",
                           "observed", "learning_ledger", event_type=event.event_type,
                           actor_type=event.actor_type, actor=event.actor, subject_label=event.subject_label,
                           rationale=event.rationale, outcome=event.outcome, evidence_ref=event.evidence_ref,
                           created_at=event.created_at, **event.details)
        action_ref = None
        if event.event_type == "next_action":
            action_key = event.id
            action_ref = _ref("next_action", action_key)
            action_text = event.details.get("action") or event.rationale
            g.node(action_ref, "next_action", action_key, action_text[:300], "observed", "learning_ledger",
                   action=action_text[:1000], status=event.details.get("next_action_status", "recommended"),
                   owner=event.details.get("owner") or event.actor_type, actor=event.actor,
                   source_event=event.id, evidence_ref=event.evidence_ref, run_ref=event.details.get("run_ref"),
                   outcome=event.outcome, created_at=event.created_at)
            g.edge(event_ref, "records_action", action_ref, evidence=f"learning_event:{event.id}",
                   reason="Action record explicitly created by this learning event", producer=event.actor)
        actor_ref = g.node(_ref("actor", f"{event.actor_type}:{event.actor}"), "actor",
                           f"{event.actor_type}:{event.actor}", f"{event.actor_type}: {event.actor}",
                           "observed", "learning_ledger", actor_type=event.actor_type, actor=event.actor)
        g.edge(actor_ref, "performed", event_ref, evidence=f"learning_event:{event.id}",
               reason="Actor recorded on learning event")
        skill_ref = event.details.get("skill_ref")
        if skill_ref:
            skill_node = g.node(_ref("knowledge_source", skill_ref), "knowledge_source", skill_ref,
                                skill_ref, "observed", "learning_ledger", source_type="skill_or_knowledge")
            g.edge(event_ref, "recalled", skill_node, evidence=f"learning_event:{event.id}",
                   reason="Knowledge or skill source recorded in recall event", producer=event.actor)
        if event.subject_ref and event.subject_ref in g.nodes:
            g.edge(event_ref, "about", event.subject_ref, evidence=f"learning_event:{event.id}",
                   reason="Subject reference validated when event was recorded")
            if action_ref and event.subject_ref != action_ref:
                g.edge(event.subject_ref, "recommends", action_ref, evidence=f"learning_event:{event.id}",
                       reason="Action explicitly linked to its selected subject", producer=event.actor)
            if event.event_type == "action_outcome" and event.subject_ref.startswith("next_action:"):
                g.nodes[event.subject_ref]["metadata"].update(
                    outcome=event.outcome, result_rationale=event.rationale,
                    result_event=event.id, result_actor=event.actor)
                if event.details.get("next_action_status"):
                    g.nodes[event.subject_ref]["metadata"]["status"] = event.details["next_action_status"]
        elif event.subject_ref and event.subject_ref.startswith("relationship:"):
            relation_id = event.subject_ref.partition(":")[2]
            relation_row = TargetRelationship.query.filter_by(id=relation_id, program_id=program.id).first()
            if relation_row:
                source, relation, target = relation_row.source_ref, relation_row.relation, relation_row.target_ref
                # NB: the metadata key must not be `assertion`: g.node() already takes that as a positional
                # parameter, so the old spelling raised TypeError on every rebuild after any relation review.
                relation_ref = g.node(_ref("relationship", relation_id), "relationship", relation_id,
                                      f"{source} —{relation}→ {target}", "observed", "learning_ledger",
                                      relation=relation, relation_assertion=relation_row.assertion,
                                      evidence_ref=relation_row.evidence_ref)
                g.edge(event_ref, "reviews", relation_ref, evidence=f"learning_event:{event.id}",
                       reason="Reviewed relationship selected from this program graph")
                g.edge(relation_ref, "source_node", source, "structural")
                g.edge(relation_ref, "target_node", target, "structural")
                if action_ref:
                    g.edge(relation_ref, "recommends", action_ref, evidence=f"learning_event:{event.id}",
                           reason="Action explicitly linked to this reviewed relationship", producer=event.actor)
        elif not event.subject_ref:
            g.edge(g.root, "contains", event_ref, "structural")
        if event.evidence_ref and event.evidence_ref in g.nodes:
            g.edge(event_ref, "cites", event.evidence_ref, evidence=f"learning_event:{event.id}",
                   reason="Evidence reference validated when event was recorded")

    _ingest_typed_links(g, program, {"endpoints": endpoints, "hyps": hyp_rows, "hyp_refs": hyps, "findings": findings,
                                     "finding_rows": finding_rows, "identities": identities, "sessions": sessions,
                                     "callbacks": callbacks})


_CWE_RE = re.compile(r"(?i)\bcwe[-_\s:]*(\d{1,5})\b|^\s*(\d{1,5})\s*$")


def _cwe_id(value) -> str | None:
    """Digits of a CWE reference ("CWE-640", "cwe_640: x", "640") or None when there is no id.

    Why: Hypothesis/Finding.cwe is free text typed by humans and agents; the technique node key must
    be stable (`technique:cwe-640`) so every claim citing the same weakness lands on one node.
    Edge case: a bare number only counts when it is the whole value ("12 findings" is not a CWE).
    """
    match = _CWE_RE.search(str(value or ""))
    return (match.group(1) or match.group(2)) if match else None


def _technique_node(g: _Graph, key: str, label: str, **meta) -> str:
    """Create/merge the `technique:<key>` node (observed: a person or tool named it) and return its ref."""
    return g.node(_ref("technique", key), "technique", key, label, "observed", "portal", **meta)


def _outcome_node(g: _Graph, text) -> str | None:
    """Create/merge the `outcome:<slug>` node for free impact text via `ont.outcome_for`; None when empty.

    The same function names outcomes for HAS_IMPACT here and for COMPLETES_ATTACK_CHAIN later, so both
    edges land on one node ("0-Click ATO" -> `outcome:0-click-ato`). The node label is the canonical
    label (or the hunter's own text for a non-canonical outcome); `severity` is node metadata.
    """
    # Redact BEFORE slugging: the slug becomes the node key/ref, which `_safe_text` cannot redact once
    # `api_key=sk_live_x` has been flattened to `api-key-sk-live-x` (a leaked secret in every ref/URL).
    found = ont.outcome_for(_safe_text(text))
    if not found:
        return None
    key, label, severity = found
    return g.node(_ref("outcome", key), "outcome", key, label, "observed", "portal", severity=severity)


def _ingest_typed_links(g: _Graph, program: Program, maps: dict) -> None:
    """Reconnect hypotheses, findings, identities, coverage and webhook callbacks with typed edges.

    Why: before this the claim/evidence/identity nodes hung off the graph by wiki edges only
    (`supported_by`, `contains`...). Here each one states a typed fact: what technique and impact a
    claim asserts, which host an identity authenticates to, which endpoint it exercised, where an
    out-of-band callback came from and what it evidences. `maps` carries what `_ingest_db` already
    loaded (endpoints, hypothesis/finding rows and refs, identities, sessions, callbacks), so no table
    is read twice except CoverageCheck. Runs INSIDE the `portal` adapter: edges get `adapter:portal`.
    Scale gate: never loops Endpoint rows; CoverageCheck is capped at COVERAGE_CAP (newest first).
    Skips are counted in `g.stats` (surfaced as `ingest_stats` by rebuild_graph), never raised.
    Derivation honesty: `observed` = read from a source row; `inferred` (finding impact via its
    hypothesis, callback -> finding, CVE id in hypothesis text) carries `rule` + `because` and is
    capped at 0.70 by the core. Edge case: a premise a human later rejects is not consulted here
    (reviews are overlaid after ingest), so those inferred edges are re-flagged only on their own review.
    """
    pid, stats = program.id, g.stats
    hyp_outcome: dict[int, tuple[str, str]] = {}  # hypothesis id -> (hypothesis ref, outcome ref)
    for hid, h in maps["hyps"].items():
        ref, evidence = maps["hyp_refs"][hid], f"portal:hypothesis:{hid}"
        if cwe := _cwe_id(h.cwe):
            g.edge(ref, "USES_TECHNIQUE", _technique_node(g, f"cwe-{cwe}", f"CWE-{cwe}", cwe_id=cwe), "observed",
                   evidence, props={"basis": "cwe"}, confidence=0.8, valid_at=h.created_at)
        safe_hint = _safe_text(h.weakness_hint or "")  # redact before slugging: the slug is the node key (see _outcome_node)
        if hint_cwe := _cwe_id(safe_hint):
            # A hint that IS a CWE id ("CWE-640") resolves to the same `technique:cwe-640` node as Hypothesis.cwe,
            # not a second `cwe_640` slug node (entity resolution: one weakness, one node).
            g.edge(ref, "USES_TECHNIQUE", _technique_node(g, f"cwe-{hint_cwe}", f"CWE-{hint_cwe}", cwe_id=hint_cwe), "observed",
                   evidence, props={"basis": "weakness_hint"}, confidence=0.8, valid_at=h.created_at)
        elif hint := ont.slug(safe_hint, "_"):
            g.edge(ref, "USES_TECHNIQUE", _technique_node(g, hint, safe_hint.strip()[:80]), "observed",
                   evidence, props={"basis": "weakness_hint"}, confidence=0.8, valid_at=h.created_at)
        if outcome := _outcome_node(g, h.impact_hypothesis):
            g.edge(ref, "HAS_IMPACT", outcome, "observed", evidence, props={"basis": "impact_hypothesis"},
                   confidence=0.8, valid_at=h.created_at)
            hyp_outcome[hid] = (ref, outcome)
        for cve_id in dict.fromkeys(c.upper() for c in CVE_RE.findall(f"{h.title} {h.attack_path}")):
            if (cve := _ref("cve", cve_id)) in g.nodes:  # only CVEs the graph already knows: never invent one from prose
                g.edge(cve, "RAISES_HYPOTHESIS", ref, "inferred", evidence, props={"basis": "cve_id_in_text"},
                       rule="cve_in_hypothesis_text@1", confidence=0.5, valid_at=h.created_at,
                       confidence_reason="CVE id appears in hypothesis title/attack_path text",
                       reason="CVE id named in the hypothesis text")

    for fid, f in maps["finding_rows"].items():
        ref, evidence = maps["findings"][fid], f"portal:finding:{fid}"
        if cwe := _cwe_id(f.cwe):
            g.edge(ref, "USES_TECHNIQUE", _technique_node(g, f"cwe-{cwe}", f"CWE-{cwe}", cwe_id=cwe), "observed",
                   evidence, props={"basis": "cwe"}, confidence=0.8, valid_at=f.created_at)
        if f.hypothesis_id in hyp_outcome:
            hyp_ref, outcome = hyp_outcome[f.hypothesis_id]
            g.edge(ref, "HAS_IMPACT", outcome, "inferred", evidence, props={"basis": "via_hypothesis"},
                   rule="finding_impact_via_hypothesis@1", because=[ont.edge_id(pid, hyp_ref, "HAS_IMPACT", outcome)],
                   confidence=0.6, valid_at=f.created_at, reason="Finding inherits the impact its hypothesis states",
                   confidence_reason="impact comes from the linked hypothesis, not the finding itself")
        related = f.related_finding_ids
        for other in related if isinstance(related, list) else []:  # junk JSON (a string/dict) must not be iterated char by char
            try:
                other_ref = maps["findings"].get(int(other))
            except (TypeError, ValueError):
                other_ref = None
            if other_ref:
                g.edge(ref, "CHAINS_WITH", other_ref, "observed", evidence, props={"basis": "related_finding_ids"},
                       confidence=0.9, valid_at=f.created_at)

    def host_of(url):
        """Known host node for a URL (or bare host string); None for junk, userinfo-only or unknown hosts."""
        try:
            return g.known_host(urlsplit(str(url or "")).hostname or url)
        except ValueError:
            return g.known_host(url)

    for label, (identity_ref, login_host, identity_id, created_at) in maps["identities"].items():
        if host := (g.known_host(login_host) if login_host else None):
            g.edge(identity_ref, "AUTHENTICATES_TO", host, "observed", f"portal:identity:{identity_id}",
                   props={"basis": "login_url"}, confidence=0.9, valid_at=created_at)
    for identity_ref, session_id, base_url, captured_at in maps["sessions"]:
        if host := host_of(base_url):  # one edge per host: when login_url names the same host the first basis wins
            g.edge(identity_ref, "AUTHENTICATES_TO", host, "observed", f"portal:auth_session:{session_id}",
                   props={"basis": "session_base_url"}, confidence=0.9, valid_at=captured_at)

    rows = (db.session.query(CoverageCheck.id, CoverageCheck.endpoint_id, CoverageCheck.vulnerability_class,
                             CoverageCheck.identity_label, CoverageCheck.status, CoverageCheck.created_at)
            .join(Endpoint, Endpoint.id == CoverageCheck.endpoint_id).join(Asset, Asset.id == Endpoint.asset_id)
            .filter(Asset.program_id == pid).order_by(CoverageCheck.id.desc()).limit(COVERAGE_CAP).all())
    if len(rows) == COVERAGE_CAP:
        stats["coverage_truncated"] = 1  # older checks beyond the cap produce no EXERCISED edge
    for row in rows:
        identity = maps["identities"].get(row.identity_label)
        if str(row.identity_label).strip().lower() == "unauthenticated":
            reason = "coverage_unauthenticated"  # no identity node exists for "nobody"
        elif not identity:
            reason = "coverage_unknown_identity"
        elif row.endpoint_id not in maps["endpoints"]:
            reason = "coverage_unresolved_endpoint"
        else:
            # Several rows for one (identity, endpoint) differ only in class/status: the registry merges
            # vulnerability_class into a sorted vulnerability_classes list; status is the newest row's.
            g.edge(identity[0], "EXERCISED", maps["endpoints"][row.endpoint_id], "observed",
                   f"portal:coverage_check:{row.id}",
                   props={"via": "coverage", "vulnerability_class": row.vulnerability_class, "status": row.status},
                   confidence=0.9, valid_at=row.created_at)
            continue
        stats[reason] = stats.get(reason, 0) + 1

    for callback_ref, callback_id, source_ip, hook_ref, finding_id, received_at in maps["callbacks"]:
        evidence = f"portal:webhook_callback:{callback_id}"
        try:
            ip = ipaddress.ip_address(str(source_ip).strip()) if source_ip else None
        except ValueError:
            ip = None
            stats["callback_invalid_ip"] = stats.get("callback_invalid_ip", 0) + 1
        if ip:
            ip_ref = g.node(_ref("ip", ip), "ip", str(ip), str(ip), "observed", "portal")
            g.edge(callback_ref, "ORIGINATED_FROM", ip_ref, "observed", evidence, confidence=0.9, valid_at=received_at)
        if finding_id in maps["findings"]:
            finding_ref = maps["findings"][finding_id]
            g.edge(callback_ref, "EVIDENCES", finding_ref, "inferred", evidence, props={"kind": "oob_callback"},
                   rule="callback_evidences_finding@1", confidence=0.6, valid_at=received_at,
                   because=[ont.edge_id(pid, finding_ref, "uses_webhook", hook_ref),
                            ont.edge_id(pid, hook_ref, "received", callback_ref)],
                   reason="Callback hit a webhook attached to this finding",
                   confidence_reason="a callback proves the payload fired, not that it proves this finding")


def replay_human(g: _Graph, program: Program) -> None:
    """Re-add persisted human rows (assertion not in DERIVED) into `g`, after ALL adapters ran.

    Why here and not inside an adapter: a human edge may touch a node only a later adapter creates
    (a pair-derived endpoint, a data_field). Replaying last means those edges are no longer skipped,
    so inference rules can consume them and they reach GRAPH.generated.jsonl.
    What: (1) human-authored nodes (non-DERIVED TargetEntity rows, none are created yet) are loaded
    into `g.nodes` as assertion "human" so edges to them validate; `rebuild_graph` skips inserting
    them (the DB row is the source of truth). (2) every human edge goes through `g.edge` with its
    stored props, numeric confidence and valid_at, so the registry validates it and the rank rule
    (human 3 > observed 2) lets it win over a derived twin.
    Edge cases: a row whose endpoint is missing from `g` is skipped (it stays in the DB untouched
    and returns when the node does). A row with an unregistered/violating predicate (v4 accepted any
    free-form relation) keeps assertion=human, its stored confidence and review_status in memory,
    and is only FLAGGED with `schema_violation` (`keep_trust`): downgrading it to inferred 0.30 would
    leak into GRAPH.generated.jsonl and the graphify export and hide the human's verdict. The DB row
    is never rewritten. The relation name is canonicalised by `g.edge` (`chains_with` -> `CHAINS_WITH`),
    so `_persist_graph` must compare human keys canonically too.
    """
    for entity in TargetEntity.query.filter(TargetEntity.program_id == program.id,
                                            ~TargetEntity.assertion.in_(DERIVED)).all():
        g.node(_ref(entity.kind, entity.canonical_key), entity.kind, entity.canonical_key, entity.label,
               "human", "human", **{k: v for k, v in entity.details.items()
                                    if k not in {"ref", "kind", "key", "label", "assertion", "source"}})
    g.extractor = None  # human rows carry their own provenance; no adapter stamp
    for relation in TargetRelationship.query.filter(
            TargetRelationship.program_id == program.id, ~TargetRelationship.assertion.in_(DERIVED)).all():
        if relation.source_ref not in g.nodes or relation.target_ref not in g.nodes:
            continue
        details = relation.details or {}
        g.edge(relation.source_ref, relation.relation, relation.target_ref,
               relation.assertion or "human", evidence=relation.evidence_ref, keep_trust=True,
               props=relation.props, confidence=relation.confidence_score, valid_at=relation.valid_at,
               reason=details.get("reason", "Persisted authored relationship"),
               producer=details.get("producer"), review_status=details.get("review_status", "human_asserted"))


_REVIEW_STATES = {"correct": "confirmed_by_human", "incorrect": "rejected_by_human",
                  "corrected": "corrected_by_human"}
CONFIRMED_CONFIDENCE = 0.95  # a human "correct" verdict floors an edge here (the only way inferred > 0.70)


def _apply_reviews(g: _Graph, program: Program) -> None:
    """Overlay the latest decisive human `relation_review` verdict onto the in-memory edges.

    Why an overlay: reviews are stored against `relationship:<id>` where the id is the deterministic
    edge id, so they survive re-derivation. Marking inline during ingest (the old design) missed every
    edge a later phase emits and every edge whose nodes did not exist yet. So `rebuild_graph` calls this
    after human replay (rules then see `rejected_by_human` and skip those premises, see
    `ont.edge_usable`) and again after inference (rule-emitted edges get marked too).
    What: per relationship id, the newest correct/incorrect/corrected event wins; the id is resolved
    to its `(src, relation, dst)` key through the PRIOR TargetRelationship row (any assertion,
    tombstones included), then `review_status`, `review_event`, `reviewed_by` are set on `g.edges[key]`
    if present. `correct` floors confidence at 0.95; `incorrect` keeps the stored confidence (the edge
    is kept and flagged, never deleted, so the verdict re-applies forever). Both apply ONLY to events
    whose `actor_type` is `human`; an agent/tool verdict yields review_status `agent_reviewed` with no
    confidence change (see the trust-boundary comment in the body).
    Idempotent: running it twice leaves identical state. Edge case: a review whose edge row was
    deleted (a vanished NON-temporal edge) cannot be resolved and is ignored until the row returns.
    """
    latest: dict[str, HuntLearningEvent] = {}
    for event in (HuntLearningEvent.query.filter_by(program_id=program.id, event_type="relation_review")
                  .filter(HuntLearningEvent.outcome.in_(list(_REVIEW_STATES)))
                  .order_by(HuntLearningEvent.created_at.asc(), HuntLearningEvent.id.asc()).yield_per(500)):
        if (event.subject_ref or "").startswith("relationship:"):
            latest[event.subject_ref.partition(":")[2]] = event
    ids = list(latest)
    for start in range(0, len(ids), 500):
        for row in db.session.query(TargetRelationship.id, TargetRelationship.source_ref,
                                    TargetRelationship.relation, TargetRelationship.target_ref).filter(
                TargetRelationship.program_id == program.id, TargetRelationship.id.in_(ids[start:start + 500])):
            edge = g.edges.get((row.source_ref, ont.canonical_predicate(row.relation) or row.relation, row.target_ref))
            if not edge:
                continue
            event = latest[row.id]
            # Trust boundary: only a HUMAN verdict changes trust. An agent/tool is steerable by untrusted
            # target content, so its verdict is recorded as `agent_reviewed` (the edge stays in the review
            # queue, keeps its confidence, is neither "proven" nor hidden from rules) and can never floor
            # confidence at 0.95 or mark an edge rejected/confirmed/corrected "by human".
            state = _REVIEW_STATES[event.outcome] if event.actor_type == "human" else "agent_reviewed"
            edge["details"].update(review_status=state, review_event=event.id, reviewed_by=event.actor)
            if state == "confirmed_by_human" and (edge.get("confidence") or 0) < CONFIRMED_CONFIDENCE:
                edge["confidence"] = CONFIRMED_CONFIDENCE
                edge["details"].update(confidence=ont.confidence_label(CONFIRMED_CONFIDENCE),
                                       confidence_reason="confirmed by human review")


def _write_artifacts(g: _Graph, recon: Path):
    """Mirror the graph to recon/GRAPH.generated.{jsonl,md} for agents that only have a shell.

    Edge lines carry the legacy keys plus v5 `props`, numeric `confidence` and ISO `valid_at`.
    """
    nodes = sorted(g.nodes.values(), key=lambda n: n["ref"])
    lines = [json.dumps({"type": "node", **{**n, "sources": sorted(s for s in n["sources"] if s)}}, sort_keys=True, ensure_ascii=False, default=str) for n in nodes]
    # Edge lines carry the v5 typed view (props, numeric confidence, valid_at) next to the legacy keys.
    lines += [json.dumps({"type": "edge", "source": s, "relation": r, "target": d, **meta,
                          "valid_at": meta["valid_at"].isoformat() if meta.get("valid_at") else None},
                         sort_keys=True, ensure_ascii=False, default=str)
              for (s, r, d), meta in sorted(g.edges.items())]
    _atomic_write(recon / "GRAPH.generated.jsonl", "\n".join(lines) + "\n")
    kinds: dict[str, int] = {}
    for n in nodes:
        kinds[n["kind"]] = kinds.get(n["kind"], 0) + 1
    md = ["# Recon graph", "", "<!-- Generated by app/services/recon_graph.py. Changes will be overwritten. -->", "",
          f"Root: `{g.root}`. Edges point away from the root. Query: `bb_graph_query` / `GET /api/programs/<id>/graph`.", "",
          "Nodes: " + ", ".join(f"{k}={v}" for k, v in sorted(kinds.items())) + f". Edges: {len(g.edges)}.", ""]
    out: dict[str, list] = {}
    for (s, r, d) in g.edges:
        out.setdefault(s, []).append((r, d))
    for ref in sorted(r for r in out if r.startswith(("host:", "program:"))):
        md.append(f"## {ref}")
        md += [f"- {r} -> `{d}`" for r, d in sorted(out[ref])[:40]]
        if len(out[ref]) > 40:
            md.append(f"- (+{len(out[ref]) - 40} more in GRAPH.generated.jsonl)")
        md.append("")
    _atomic_write(recon / "GRAPH.generated.md", "\n".join(md))


def _write_graphify(g: _Graph, recon: Path, rel_root: str):
    """Same graph in graphify's node-link schema, so `graphify query/explain/path` and
    `graphify merge-graphs` see recon entities. Node label == hostname/ip/cve id."""
    nid = lambda ref: f"recon:{g.slug}:{ref}"
    facts: dict[str, dict[str, list]] = {}  # host -> {ips: [...], ports: [...], ...} so query output carries them without a traversal
    for (src, rel, dst) in g.edges:
        field = {"resolves_to": "ips", "exposes": "ports", "runs": "tech", "cname_to": "cname", "affected_by": "cves"}.get(rel)
        if field and src.startswith("host:"):
            facts.setdefault(src, {}).setdefault(field, []).append(dst.partition(":")[2].replace(src.partition(":")[2] + ":", ""))
    summary = lambda n: " ".join(([f"tier={n['metadata']['tier']}({n['metadata']['tier_score']})"] if "tier" in n["metadata"] else []) + [f"{k}={','.join(v[:6])}{'+%d' % (len(v) - 6) if len(v) > 6 else ''}" for k, v in facts.get(n["ref"], {}).items()] +
                                  [f"{k}={str(v)[:60]}" for k, v in n["metadata"].items() if isinstance(v, (str, int, float, bool)) and not k.startswith("tier")][:8])
    included_refs = {n["ref"] for n in g.nodes.values() if n["kind"] != "recon_record"}
    nodes = [{"id": nid(n["ref"]), "label": n["key"] if n["kind"] != "endpoint" else n["label"], "norm_label": n["key"].lower(),
              "file_type": "recon", "recon_kind": n["kind"], "source_file": f"{rel_root}/recon/GRAPH.generated.jsonl",
              "source_location": n["ref"] + (" | " + summary(n) if summary(n) else ""), "community_name": f"recon:{g.slug}", **{f"m_{k}": v for k, v in n["metadata"].items() if isinstance(v, (str, int, float, bool))}}
             for n in g.nodes.values() if n["ref"] in included_refs]
    # confidence_score is the edge's numeric confidence. Structural membership stays 0.0 as before so
    # navigation edges never outrank facts in graphify queries.
    links = [{"source": nid(s), "target": nid(d), "relation": r, "confidence": "EXTRACTED" if m["assertion"] in ("observed", "human") else "INFERRED",
              "confidence_score": 0.0 if m["assertion"] == "structural" else m.get("confidence", 0.7),
              "m_assertion": m["assertion"], "m_review_status": m["details"].get("review_status"),
              "weight": 1.0, "source_file": f"{rel_root}/recon/GRAPH.generated.jsonl"}
             for (s, r, d), m in g.edges.items() if s in included_refs and d in included_refs]
    _atomic_write(recon / "GRAPH.graphify.json", json.dumps({"directed": True, "multigraph": False, "graph": {}, "nodes": nodes, "links": links}))


# ── adapters (ingest seam) ───────────────────────────────────────────────────
# An adapter is `fn(g, program, recon) -> None` that reads ONE source and emits nodes/edges only through
# `g.node` / `g.edge` (contract: documentations/system/20-recon-engine.md). `rebuild_graph` runs them in
# registration order. No plugin discovery: later sources (skills, memory, payloads) call
# `register_adapter` from their own module.
ADAPTERS: list[tuple[str, Callable, bool]] = []  # (name, fn(g, program, recon), builtin)

# Extra inference seam: `fn(g)` passes run right AFTER the built-in chain rules (`graph_infer.RULES`) and
# before link_hosts. Empty by default; tests and extensions append here. A pass must skip premises
# for which `ont.edge_usable(edge)` is False.
DERIVE_PASSES: list[Callable] = []

TOMBSTONE_CAP = 5000  # retired (invalid_at set) derived rows kept per program; oldest expired_at pruned first


def register_adapter(name: str, fn, builtin: bool = False) -> None:
    """Add an ingest adapter, or replace the one with the same name (position kept).

    `builtin=True` marks code shipped with the app: its exception is a bug and propagates out of
    `rebuild_graph`. A non-builtin (extension) adapter is failure-isolated: see `_run_adapters`.
    Replacing keeps the original slot so re-registering on a reload does not reorder the build.
    """
    for index, (existing, _fn, _builtin) in enumerate(ADAPTERS):
        if existing == name:
            ADAPTERS[index] = (name, fn, builtin)
            return
    ADAPTERS.append((name, fn, builtin))


def unregister_adapter(name: str) -> None:
    """Remove an adapter by name (no-op when absent). Meant for tests and extension teardown."""
    ADAPTERS[:] = [entry for entry in ADAPTERS if entry[0] != name]


def _run_adapters(g: _Graph, program: Program, recon: Path) -> dict:
    """Run every registered adapter in order; return `{name: error}` for failed NON-builtin ones.

    Sets `g.extractor = "adapter:<name>"` around each call so every edge it emits is stamped.
    Failure policy: a builtin adapter raising is a bug and propagates (nothing persisted yet, so the
    old graph stays intact). A non-builtin one is caught, its session is rolled back (a failed
    query would otherwise poison the rest of the build), and the rebuild continues. Corner: edges it
    emitted before failing stay in `g`, while facts it never got to emit are retired as tombstones
    and reopen (with history) on the next healthy build; the error is reported, not hidden.
    """
    errors: dict[str, str] = {}
    for name, fn, builtin in list(ADAPTERS):
        g.extractor = f"adapter:{name}"
        g.sandboxed = not builtin  # extension adapters are held to the contract in `_Graph.edge`/`node`
        try:
            fn(g, program, recon)
        except Exception as exc:  # noqa: BLE001 - extension code is untrusted by definition
            if builtin:
                raise
            db.session.rollback()
            errors[name] = _safe_text(f"{type(exc).__name__}: {exc}")[:300]
    g.extractor = None
    g.sandboxed = False
    return errors


# Late-bound lambdas (not the function objects): tests and callers that patch `_ingest_files` /
# `_ingest_db` on the module keep working, and a patched builtin that raises still propagates.
register_adapter("files", lambda g, program, recon: _ingest_files(g, recon), builtin=True)
register_adapter("portal", lambda g, program, recon: _ingest_db(g, program), builtin=True)
register_adapter("http_pairs", lambda g, program, recon: graph_ingest.ingest_http_pairs(g, program, recon), builtin=True)


# One lock per program: both the API and portal routes rebuild lazily when stale, so two requests can
# rebuild the same program at once; unserialised, the second delete+insert races the first.
# ponytail: process-local; multiple workers need a DB advisory row.
_REBUILD_LOCKS: dict[int, threading.Lock] = {}
_REBUILD_LOCKS_GUARD = threading.Lock()


def _rebuild_lock(program_id: int) -> threading.Lock:
    """Return the (created-on-demand) rebuild lock for one program."""
    with _REBUILD_LOCKS_GUARD:
        return _REBUILD_LOCKS.setdefault(program_id, threading.Lock())


def _persist_graph(g: _Graph, program: Program) -> int:
    """Write `g` to TargetEntity/TargetRelationship with bi-temporal retire/reopen; return #retired.

    Rules (one transaction, committed once by the caller):
    1. Snapshot prior DERIVED rows of TEMPORAL predicates (live + tombstoned) by key.
    2. Collect `human_keys` (rows whose assertion is not derived, relation canonicalised): never
       deleted, never re-inserted, so a derived twin cannot violate uq_target_relationship.
    3. Delete derived rows WHERE invalid_at IS NULL (existing tombstones survive) and the tombstones
       whose key is derived again now (they are re-inserted live).
    4. Insert entities (skipping human-authored ones), then edges (skipping human_keys). A temporal
       edge without an adapter valid_at inherits the prior row's, else the build clock. A re-derived
       tombstone gets `{invalid_at, expired_at, restored_at}` appended to details.history (cap 10),
       keeping valid_at and the deterministic id, so reopening loses nothing.
    5. A prior LIVE temporal key absent from `g` is re-inserted as a tombstone (same id/props/details,
       invalid_at = expired_at = g.now, details.invalidated_reason). Derived rules re-run from live
       premises only, so retiring a premise retires its conclusions in the same pass (cascade).
    6. Prune tombstones beyond TOMBSTONE_CAP, oldest expired_at first.
    Non-temporal predicates (all legacy wiki ones) are simply deleted and re-inserted as before.
    """
    pid, now = program.id, g.now
    temporal = ont.temporal_predicates()
    prior: dict[tuple, object] = {}
    if temporal:
        for row in db.session.query(
                TargetRelationship.id, TargetRelationship.source_ref, TargetRelationship.relation,
                TargetRelationship.target_ref, TargetRelationship.assertion, TargetRelationship.evidence_ref,
                TargetRelationship._details.label("details"), TargetRelationship._props.label("props"),
                TargetRelationship.confidence_score, TargetRelationship.valid_at, TargetRelationship.invalid_at,
                TargetRelationship.expired_at, TargetRelationship.created_at).filter(
                TargetRelationship.program_id == pid, TargetRelationship.relation.in_(temporal),
                TargetRelationship.assertion.in_(DERIVED)):
            prior[(row.source_ref, row.relation, row.target_ref)] = row
    # Canonical relation: `replay_human` -> `g.edge` keys edges on the canonical predicate, so a stored v4 human
    # row `chains_with` must shadow the in-memory `CHAINS_WITH` edge, else a second human row is minted per rebuild.
    human_keys = {(r.source_ref, ont.canonical_predicate(r.relation) or r.relation, r.target_ref) for r in db.session.query(
        TargetRelationship.source_ref, TargetRelationship.relation, TargetRelationship.target_ref).filter(
        TargetRelationship.program_id == pid, ~TargetRelationship.assertion.in_(DERIVED))}
    human_nodes = {_ref(k, c) for k, c in db.session.query(TargetEntity.kind, TargetEntity.canonical_key).filter(
        TargetEntity.program_id == pid, ~TargetEntity.assertion.in_(DERIVED))}

    TargetRelationship.query.filter(TargetRelationship.program_id == pid, TargetRelationship.assertion.in_(DERIVED),
                                    TargetRelationship.invalid_at.is_(None)).delete(synchronize_session=False)
    # Re-derived tombstones are deleted and re-inserted live. Scan ALL tombstones (not just `prior`, which is
    # limited to currently-temporal predicates) so a predicate later made non-temporal cannot leave a
    # tombstone that collides with its re-derived live row on uq_target_relationship.
    reopened = [t.id for t in db.session.query(
        TargetRelationship.id, TargetRelationship.source_ref, TargetRelationship.relation, TargetRelationship.target_ref).filter(
        TargetRelationship.program_id == pid, TargetRelationship.assertion.in_(DERIVED), TargetRelationship.invalid_at.isnot(None))
        if (t.source_ref, t.relation, t.target_ref) in g.edges and (t.source_ref, t.relation, t.target_ref) not in human_keys]
    for start in range(0, len(reopened), 500):
        TargetRelationship.query.filter(TargetRelationship.program_id == pid,
                                        TargetRelationship.id.in_(reopened[start:start + 500])).delete(synchronize_session=False)
    TargetEntity.query.filter(TargetEntity.program_id == pid, TargetEntity.assertion.in_(DERIVED)).delete(synchronize_session=False)
    db.session.bulk_insert_mappings(TargetEntity, [
        {"id": f"ent_{hashlib.sha1((str(pid) + n['ref']).encode()).hexdigest()[:32]}", "program_id": pid, "kind": n["kind"], "canonical_key": n["ref"].partition(":")[2],
         "label": n["label"], "assertion": n["assertion"] if n["assertion"] in DERIVED else "observed",
         "source_ref": ",".join(sorted(s for s in n["sources"] if s))[:200], "_details": json.dumps(n["metadata"], default=str)}
        for n in g.nodes.values() if n["ref"] not in human_nodes])

    iso = lambda value: value.isoformat() if value else None  # noqa: E731
    rows = []
    for key, m in g.edges.items():
        if key in human_keys:
            continue
        s, r, d = key
        old = prior.get(key)
        details = m.get("details") or {}
        if r in temporal:
            m["valid_at"] = m.get("valid_at") or (old.valid_at if old else None) or now
            history = list(json.loads(old.details or "{}").get("history") or []) if old else []
            if old is not None and old.invalid_at is not None:
                history.append({"invalid_at": iso(old.invalid_at), "expired_at": iso(old.expired_at), "restored_at": iso(now)})
            if history:
                details["history"] = history[-10:]
        rows.append({"id": ont.edge_id(pid, s, r, d), "program_id": pid, "source_ref": s, "relation": r, "target_ref": d,
                     "assertion": m["assertion"], "evidence_ref": m["evidence_ref"],
                     "_details": json.dumps(details, default=str), "_props": json.dumps(m.get("props") or {}, default=str),
                     "confidence_score": m.get("confidence"), "valid_at": m.get("valid_at"),
                     "invalid_at": None, "expired_at": None})
    invalidated = 0
    for key, old in prior.items():
        if old.invalid_at is None and key not in g.edges and key not in human_keys:
            retired = json.loads(old.details or "{}")
            retired["invalidated_reason"] = "source_no_longer_supports"
            rows.append({"id": old.id, "program_id": pid, "source_ref": key[0], "relation": key[1], "target_ref": key[2],
                         "assertion": old.assertion, "evidence_ref": old.evidence_ref,
                         "_details": json.dumps(retired, default=str), "_props": old.props or "{}",
                         "confidence_score": old.confidence_score, "valid_at": old.valid_at,
                         "invalid_at": now, "expired_at": now, "created_at": old.created_at})
            invalidated += 1
    db.session.bulk_insert_mappings(TargetRelationship, rows)
    excess = [row.id for row in db.session.query(TargetRelationship.id).filter(
        TargetRelationship.program_id == pid, TargetRelationship.assertion.in_(DERIVED),
        TargetRelationship.invalid_at.isnot(None)).order_by(
        TargetRelationship.expired_at.desc(), TargetRelationship.id).offset(TOMBSTONE_CAP)]
    for start in range(0, len(excess), 500):
        TargetRelationship.query.filter(TargetRelationship.program_id == pid,
                                        TargetRelationship.id.in_(excess[start:start + 500])).delete(synchronize_session=False)
    return invalidated


def rebuild_graph(program: Program, merge_shared: bool = True) -> dict:
    """Idempotent full rebuild of the graph; returns counts plus `schema_violations`, `invalidated`, `adapter_errors`, `ingest_stats`.

    The merge_shared keyword is retained for callers. Rebuilds only publish program artifacts.

    Fixed phase order (the adapter contract): 1. ingest adapters in registration order (`files`,
    `portal`, then extensions); 2. `replay_human` then `_apply_reviews`; 3. inference (`graph_infer.RULES`
    R0..R4, reviews re-applied after each rule that added edges, then any `DERIVE_PASSES`);
    4. `_apply_reviews` again so rule-emitted edges are marked; 5. `link_hosts`, `prioritize`,
    `orphans_to_root`; 6. persist (bi-temporal, see `_persist_graph`) and write artifacts.
    Serialised per program by a lock. Derived rows are rebuilt from scratch; human rows are never
    deleted. Temporal edges that vanished are retired (tombstoned), not deleted, and come back with
    history when their source returns; `invalidated` is how many were retired THIS build.
    `schema_violations` counts quarantined edges so a silently downgraded producer is visible, and
    `adapter_errors` maps a failed extension adapter to its error text. Edge case: `edges` counts live
    graph edges only (tombstones are history, not graph); `truncated` maps a chain rule to how many
    items its fan-out caps cut (empty when none); `ingest_stats` counts rows an adapter skipped
    on purpose (e.g. coverage rows for the `unauthenticated` identity). A builtin adapter failing raises before
    anything is written, so the previous graph is untouched.
    """
    with _rebuild_lock(program.id):
        recon = ensure_program_workspace(program) / "recon"
        g = _Graph(program)
        adapter_errors = _run_adapters(g, program, recon)
        replay_human(g, program)
        _apply_reviews(g, program)
        truncated = graph_infer.run_rules(g, after_rule=lambda: _apply_reviews(g, program))
        for derive in DERIVE_PASSES:
            derive(g)
        _apply_reviews(g, program)
        g.link_hosts()
        g.prioritize()
        g.orphans_to_root()
        invalidated = _persist_graph(g, program)
        db.session.commit()
        _write_artifacts(g, recon)
        _write_graphify(g, recon, f"programs/{g.slug}")
        violations = sum(1 for m in g.edges.values() if m["details"].get("schema_violation"))
        return {"root": g.root, "nodes": len(g.nodes), "edges": len(g.edges), "merged_into_shared": False,
                "schema_violations": violations, "invalidated": invalidated, "adapter_errors": adapter_errors,
                "truncated": truncated, "ingest_stats": dict(g.stats)}


# ── query interface ─────────────────────────────────────────────────────────

# A hunt-graph walk (see bb-huge SKILL.md) fires many bb_graph_query calls per session;
# without this, each one reloaded every node/edge row for the whole program from scratch.
# Cache keyed by the program's current build generation (its newest TargetEntity.created_at),
# so a rebuild invalidates it automatically and callers never see stale data.
# ponytail: process-local dict, not shared across workers; a multi-process deployment just
# gets one cache per worker, which is still a net win. Bounded to a handful of programs so
# a long-running server scanning many programs doesn't grow this unboundedly.
_GRAPH_LOAD_CACHE: "OrderedDict[int, tuple]" = OrderedDict()
_GRAPH_LOAD_CACHE_MAX = 16
_GRAPH_LOAD_CACHE_LOCK = threading.Lock()


def _graph_generation(program_id: int):
    """Cheap fingerprint of the current graph build: its newest node's created_at."""
    return db.session.query(db.func.max(TargetEntity.created_at)).filter_by(program_id=program_id).scalar()


def _load(program_id: int):
    """Load (and cache by build generation) every node and edge row of a program.

    Tombstoned (retired) edges are cached too, so `as_of` / `include_invalid` queries need no second
    load; every consumer must filter them through `ont.edge_live`. Rows are detached so the cache
    outlives the request session. `create_learning_event` drops the entry after writing a human row.
    """
    generation = _graph_generation(program_id)
    with _GRAPH_LOAD_CACHE_LOCK:
        cached = _GRAPH_LOAD_CACHE.get(program_id)
        if cached and cached[0] == generation:
            _GRAPH_LOAD_CACHE.move_to_end(program_id)
            return cached[1], cached[2]
    node_rows = TargetEntity.query.filter_by(program_id=program_id).all()
    rel_rows = TargetRelationship.query.filter_by(program_id=program_id).all()
    for row in (*node_rows, *rel_rows):
        db.session.expunge(row)  # detach so the cache outlives this request's session safely
    nodes = {_ref(e.kind, e.canonical_key): e for e in node_rows}
    with _GRAPH_LOAD_CACHE_LOCK:
        _GRAPH_LOAD_CACHE[program_id] = (generation, nodes, rel_rows)
        _GRAPH_LOAD_CACHE.move_to_end(program_id)
        while len(_GRAPH_LOAD_CACHE) > _GRAPH_LOAD_CACHE_MAX:
            _GRAPH_LOAD_CACHE.popitem(last=False)
    return nodes, rel_rows


def relationship_review_queue(program_id: int, offset: int = 0, limit: int = 100) -> dict:
    """Page LIVE inferred links that still need a human or agent review (retired tombstones are history, not work).

    Schema-violating (quarantined) edges are stored as inferred + review_status=needs_review, so they
    surface here with `details.schema_violation` explaining why; a human verdict removes them.
    """
    if offset < 0 or not 1 <= limit <= 200:
        raise ValueError("offset must be non-negative and limit must be between 1 and 200")
    selected, total = [], 0
    for edge in (TargetRelationship.query.filter_by(program_id=program_id, assertion="inferred")
                 .filter(TargetRelationship.invalid_at.is_(None), TargetRelationship.expired_at.is_(None))  # not tombstones
                 .order_by(TargetRelationship.source_ref, TargetRelationship.relation, TargetRelationship.target_ref)
                 .yield_per(500)):
        state = (edge.details or {}).get("review_status", "unreviewed")
        if state in {"supported", "confirmed_by_human", "rejected_by_human", "corrected_by_human"}:
            continue
        if offset <= total < offset + limit:
            selected.append(edge)
        total += 1
    refs = {ref for edge in selected for ref in (edge.source_ref, edge.target_ref)}
    entity_ids = [f"ent_{hashlib.sha1((str(program_id) + ref).encode()).hexdigest()[:32]}" for ref in refs]
    nodes = {f"{node.kind}:{node.canonical_key}": graph_entity_dict(node)
             for node in TargetEntity.query.filter_by(program_id=program_id).filter(TargetEntity.id.in_(entity_ids)).all()} if entity_ids else {}
    items = [{"relationship": edge.to_dict(), "source": nodes.get(edge.source_ref), "target": nodes.get(edge.target_ref)}
             for edge in selected]
    return {"program_id": program_id, "offset": offset, "limit": limit, "total": total,
            "has_more": offset + len(selected) < total,
            "start": selected[0].source_ref if selected else None,
            "nodes": [nodes[ref] for ref in refs if ref in nodes],
            "edges": [edge.to_dict() for edge in selected], "items": items,
            "queue": "needs_review"}


def unlinked_node_queue(program_id: int, offset: int = 0, limit: int = 100, include_provenance: bool = False) -> dict:
    """Page nodes with no semantic link yet, each with `expected` predicates that would connect it.

    "Linked" means at least one LIVE, SEMANTIC (registry family not structural/provenance), non-quarantined
    edge in either direction. So `contains`, `supports`, `mentions_host`, `documents_host`... and edges
    whose assertion is `structural` never count, and neither does an edge flagged `schema_violation`
    or a retired tombstone: the legacy 99% of edges stop hiding nodes nobody has actually connected.
    Provenance/meta kinds (recon_record, source_artifact, collection, recon_entry, pipeline_*,
    learning_event, actor, knowledge_source, relationship) are exempt unless `include_provenance`;
    the program root is always exempt. An edge whose OTHER end is a provenance/meta node (a
    `recon_entry` -identifies-> technology, a `learning_event` -records_action-> next_action, the program
    root) does not count either: being attached to your own bookkeeping record is not being connected to
    the hunt. A live HUMAN edge counts whatever its predicate (a v4 free-form relation is still a human's
    statement), unless the predicate is registered structural/provenance.
    Edge case: the filtering is done in SQL (registered semantic predicate names, no `schema_violation`
    marker in details) so it stays cheap on ~300k edges; the kind test is on the ref prefix in Python.
    """
    if offset < 0 or not 1 <= limit <= 200:
        raise ValueError("offset must be non-negative and limit must be between 1 and 200")
    semantic = [name for name in ont.PREDICATES if ont.is_semantic(name)]
    linked = set()
    non_semantic = [name for name in ont.PREDICATES if not ont.is_semantic(name)]
    counts = db.or_(db.and_(TargetRelationship.relation.in_(semantic), TargetRelationship.assertion != "structural",
                            ~TargetRelationship._details.like('%"schema_violation"%')),
                    db.and_(TargetRelationship.assertion == "human", TargetRelationship.relation.notin_(non_semantic)))
    for source, target in (db.session.query(TargetRelationship.source_ref, TargetRelationship.target_ref)
                           .filter(TargetRelationship.program_id == program_id, counts,
                                   TargetRelationship.invalid_at.is_(None), TargetRelationship.expired_at.is_(None)).yield_per(2000)):
        if source.partition(":")[0] in ont.LINKAGE_EXEMPT_KINDS or target.partition(":")[0] in ont.LINKAGE_EXEMPT_KINDS:
            continue
        linked.add(source)
        linked.add(target)
    nodes = TargetEntity.query.filter_by(program_id=program_id).filter(TargetEntity.kind != "program")
    if not include_provenance:
        nodes = nodes.filter(TargetEntity.kind.notin_(sorted(ont.LINKAGE_EXEMPT_KINDS)))
    selected, total = [], 0
    for node in nodes.order_by(TargetEntity.kind, TargetEntity.canonical_key).yield_per(500):
        ref = _ref(node.kind, node.canonical_key)
        if ref in linked:
            continue
        if offset <= total < offset + limit:
            selected.append({**graph_entity_dict(node), "expected": ont.expected_links(node.kind)})
        total += 1
    return {"program_id": program_id, "offset": offset, "limit": limit, "total": total,
            "has_more": offset + len(selected) < total, "nodes": selected,
            "queue": "unlinked_nodes"}


def relationship_conflict_queue(program_id: int, offset: int = 0, limit: int = 100) -> dict:
    """Page relationships with explicitly conflicting human/agent review history."""
    if offset < 0 or not 1 <= limit <= 200:
        raise ValueError("offset must be non-negative and limit must be between 1 and 200")
    grouped = {}
    events = (HuntLearningEvent.query.filter_by(program_id=program_id, event_type="relation_review")
              .filter(HuntLearningEvent.outcome.in_(["correct", "incorrect", "corrected"]))
              .order_by(HuntLearningEvent.created_at.asc(), HuntLearningEvent.id.asc()).yield_per(500))
    for event in events:
        if not (event.subject_ref or "").startswith("relationship:"):
            continue
        bucket = grouped.setdefault(event.subject_ref, {"events": [], "outcomes": set(), "corrections": set()})
        bucket["events"].append(event)
        bucket["outcomes"].add(event.outcome)
        if event.outcome == "corrected":
            details = event.details or {}
            correction = (details.get("corrected_source_ref"), details.get("corrected_relation"),
                          details.get("corrected_target_ref"))
            if not all(correction):
                row = TargetRelationship.query.filter_by(
                    program_id=program_id, evidence_ref=f"learning_event:{event.id}").first()
                correction = (row.source_ref, row.relation, row.target_ref) if row else None
            if correction:
                bucket["corrections"].add(correction)
    conflicts = []
    for subject_ref, bucket in sorted(grouped.items()):
        reasons = []
        if "correct" in bucket["outcomes"] and bucket["outcomes"] & {"incorrect", "corrected"}:
            reasons.append("reviews disagree about whether the original relationship is correct")
        if len(bucket["corrections"]) > 1:
            reasons.append("different replacement relationships were recorded")
        if reasons:
            conflicts.append((subject_ref, bucket, reasons))
    page = conflicts[offset:offset + limit]
    relation_ids = [subject_ref.partition(":")[2] for subject_ref, _, _ in page]
    relations = {f"relationship:{row.id}": row for row in TargetRelationship.query.filter(
        TargetRelationship.program_id == program_id, TargetRelationship.id.in_(relation_ids)).all()} if relation_ids else {}
    refs = {ref for row in relations.values() for ref in (row.source_ref, row.target_ref)}
    ids = [f"ent_{hashlib.sha1((str(program_id) + ref).encode()).hexdigest()[:32]}" for ref in refs]
    nodes = {f"{node.kind}:{node.canonical_key}": graph_entity_dict(node)
             for node in TargetEntity.query.filter_by(program_id=program_id).filter(TargetEntity.id.in_(ids)).all()} if ids else {}
    items = []
    for subject_ref, bucket, reasons in page:
        relation = relations.get(subject_ref)
        reviews = bucket["events"]
        items.append({"subject_ref": subject_ref, "relationship": relation.to_dict() if relation else None,
                      "source": nodes.get(relation.source_ref) if relation else None,
                      "target": nodes.get(relation.target_ref) if relation else None,
                      "conflict_reasons": reasons, "review_count": len(reviews),
                      "reviews": [event.to_dict() for event in reviews[-20:]],
                      "latest_review": reviews[-1].to_dict()})
    return {"program_id": program_id, "offset": offset, "limit": limit, "total": len(conflicts),
            "has_more": offset + len(page) < len(conflicts), "items": items,
            "nodes": [nodes[ref] for ref in refs if ref in nodes],
            "edges": [relation.to_dict() for relation in relations.values()],
            "queue": "contradictory_reviews"}


def graph_needs_rebuild(program: Program) -> bool:
    """Compare graph generation time with persisted sources and recon file mtimes.

    True when the graph is missing, built by another schema version, or any source row (including
    CoverageCheck, which feeds EXERCISED edges) or recon file is newer than the build. Cannot see
    deletions: max(updated_at) never moves when a row is deleted (use rebuild=true).
    """
    latest_node = TargetEntity.query.filter_by(program_id=program.id).order_by(TargetEntity.created_at.desc()).first()
    if not latest_node:
        return True
    root = TargetEntity.query.filter_by(program_id=program.id, kind="program",
                                        canonical_key=program.workspace_slug or str(program.id)).first()
    if not root or root.details.get("graph_schema_version") != GRAPH_SCHEMA_VERSION:
        return True
    def to_timestamp(value):
        if not value:
            return 0
        return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value).timestamp()

    built_at = to_timestamp(latest_node.created_at)
    models = ((Asset, Asset.updated_at), (Endpoint, Endpoint.updated_at),
              (ReconEntry, ReconEntry.created_at), (Observation, Observation.updated_at),
              (Hypothesis, Hypothesis.updated_at), (Finding, Finding.updated_at),
              (Artifact, Artifact.uploaded_at), (Identity, Identity.updated_at),
              (AuthSession, AuthSession.updated_at), (ProgramWebhook, ProgramWebhook.updated_at),
              (WebhookCallback, WebhookCallback.created_at), (PipelineJob, PipelineJob.started_at),
              (PipelineJob, PipelineJob.finished_at), (Program, Program.updated_at),
              (HuntLearningEvent, HuntLearningEvent.created_at), (CoverageCheck, CoverageCheck.updated_at))
    for model, column in models:
        if model is CoverageCheck:  # no program_id of its own: Endpoint -> Asset -> program (typed EXERCISED edges)
            latest = (db.session.query(db.func.max(column)).join(Endpoint, Endpoint.id == CoverageCheck.endpoint_id)
                      .join(Asset, Asset.id == Endpoint.asset_id).filter(Asset.program_id == program.id).scalar())
        elif model is Endpoint:
            latest = db.session.query(db.func.max(column)).join(Asset).filter(Asset.program_id == program.id).scalar()
        elif model is WebhookCallback:
            latest = db.session.query(db.func.max(column)).join(ProgramWebhook).filter(ProgramWebhook.program_id == program.id).scalar()
        elif model is Program:
            latest = db.session.query(db.func.max(column)).filter(Program.id == program.id).scalar()
        else:
            latest = db.session.query(db.func.max(column)).filter(model.program_id == program.id).scalar()
        if latest and to_timestamp(latest) > built_at:
            return True
    recon = ensure_program_workspace(program) / "recon"
    generated = {"GRAPH.generated.jsonl", "GRAPH.generated.md", "GRAPH.graphify.json",
                 "RECON_INDEX.generated.md", "pipeline-status.generated.md"}
    for path in recon.rglob("*"):
        if path.is_file() and not path.is_symlink() and path.name not in generated and not (path.name.startswith("portal-") and path.name.endswith(".generated.jsonl")):
            if path.stat().st_mtime > built_at + 1:
                return True
    return False


def read_source_records(program: Program, relative: str, offset: int = 0, limit: int = 50) -> dict:
    """Read a bounded, redacted page from one program-owned recon source file."""
    relative = str(relative or "").replace("\\", "/")
    if not relative or relative.startswith("/") or ".." in Path(relative).parts:
        raise ValueError("source path must be relative to this program's recon workspace")
    root = (ensure_program_workspace(program) / "recon").resolve()
    candidate = root / relative
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError):
        raise ValueError("source file is not inside this program's recon workspace") from None
    if candidate.is_symlink() or not resolved.is_file():
        raise ValueError("source path must refer to a regular file")
    if ".body." in relative.lower() or relative.lower().endswith(".body"):
        raise ValueError("raw HTTP response bodies are not previewed")
    if offset < 0 or not 1 <= limit <= 100:
        raise ValueError("offset must be non-negative and limit must be between 1 and 100")

    suffix = resolved.suffix.lower()
    allowed = {".jsonl", ".ndjson", ".json", ".csv", ".tsv", ".txt", ".md",
               ".headers", ".hdr", ".meta", ".status", ".err"}
    if suffix not in allowed:
        raise ValueError("this source format is available as an artifact but is not previewable")

    def item(index, value, source_line=None):
        if isinstance(value, dict):
            raw = json.dumps({str(k): v for k, v in value.items()}, sort_keys=True, ensure_ascii=True, default=str)
            key = hashlib.sha1(f"{relative}:{index}:{raw}".encode()).hexdigest()
            data = _bounded_safe_record(value)
            location = f"recon/{relative}:{source_line}" if source_line else f"recon/{relative}#record={index}"
            host_value = next((value.get(name) for name in ("host", "hostname", "identifier", "domain") if value.get(name)), None)
            host = norm_host(host_value)
            if not host and isinstance(value.get("url"), str):
                try:
                    host = norm_host(urlsplit(value["url"]).hostname)
                except ValueError:
                    host = None
            links = [{"ref": _ref("host", host), "assertion": "observed"}] if host else []
        else:
            raw = str(value)
            key = hashlib.sha1(f"{relative}:{index}:{raw}".encode()).hexdigest()
            data = {"text": _safe_text(raw.strip())[:500]}
            location = f"recon/{relative}:{source_line or index}"
            links = [{"ref": _ref("host", host), "assertion": "inferred"}
                     for host in dict.fromkeys(norm_host(token) for token in HOST_IN_TEXT.findall(raw.lower())) if host]
        return {"record_key": key, "location": location, "data": data, "links": links}

    records = []
    has_more = False
    if suffix in {".jsonl", ".ndjson"}:
        with resolved.open(encoding="utf-8", errors="replace") as source:
            for line_number, line in enumerate(source, 1):
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                if line_number <= offset:
                    continue
                if len(records) == limit:
                    has_more = True
                    break
                records.append(item(line_number, row, line_number))
    elif suffix == ".json":
        if resolved.stat().st_size > MAX_GENERIC_FILE_BYTES:
            raise ValueError("large JSON documents are available as source artifacts, but their rows are not paged yet")
        try:
            payload = json.loads(resolved.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            raise ValueError("source JSON could not be parsed") from None
        entries = payload if isinstance(payload, list) else [payload]
        page = entries[offset:offset + limit + 1]
        has_more = len(page) > limit
        records = [item(index + 1, row) for index, row in enumerate(page[:limit]) if isinstance(row, dict)]
    elif suffix in {".csv", ".tsv"}:
        with resolved.open(encoding="utf-8", errors="replace", newline="") as source:
            rows = csv.DictReader(source, delimiter="\t" if suffix == ".tsv" else ",")
            for index, row in enumerate(rows, 1):
                if index <= offset:
                    continue
                if len(records) == limit:
                    has_more = True
                    break
                records.append(item(index, row, rows.line_num))
    else:
        with resolved.open(encoding="utf-8", errors="replace") as source:
            for line_number, line in enumerate(source, 1):
                if not line.strip() or line_number <= offset:
                    continue
                if len(records) == limit:
                    has_more = True
                    break
                records.append(item(line_number, line, line_number))
    keys = {record["record_key"] for record in records}
    stored = {row.canonical_key for row in TargetEntity.query.filter_by(program_id=program.id, kind="recon_record")
              .filter(TargetEntity.canonical_key.in_(keys)).all()} if keys else set()
    host_keys = {link["ref"].partition(":")[2] for record in records for link in record["links"]
                 if link["ref"].startswith("host:")}
    stored_hosts = {row.canonical_key for row in TargetEntity.query.filter_by(program_id=program.id, kind="host")
                    .filter(TargetEntity.canonical_key.in_(host_keys)).all()} if host_keys else set()
    for record in records:
        record["persisted"] = record["record_key"] in stored
        record["ref"] = _ref("recon_record", record["record_key"]) if record["persisted"] else None
        for link in record["links"]:
            link["available"] = link["ref"].partition(":")[2] in stored_hosts
    return {"path": relative, "offset": offset, "limit": limit, "records": records, "has_more": has_more}


def resolve_candidates(nodes: dict, ref: str) -> list[str]:
    """Return deterministic candidates; never select among ambiguous substring matches."""
    if ref in nodes:
        return [ref]
    hits = [r for r in nodes if ref.lower() in r.lower()]
    exact = [r for r in hits if r.split(":", 1)[-1].lower() == ref.lower()]
    pool = exact or hits
    if len(pool) > 1 and f"host:{ref.lower()}" in pool:  # a bare hostname means the host, not its takeover/port nodes
        return [f"host:{ref.lower()}"]
    return sorted(pool)


def resolve(nodes: dict, ref: str) -> str | None:
    """Exact ref, else a unique substring match on the ref (e.g. 'api.ezviz.com')."""
    candidates = resolve_candidates(nodes, ref)
    return candidates[0] if len(candidates) == 1 else None


def _edge_line(r) -> str:
    """One text line for an edge: `src -PRED{k=v,...}-> dst [obs .85]`.

    Why: the old line said only "A -rel-> B"; agents reading `text` now also see the typed props and how
    much to trust the edge (obs/~inf/hum/str + confidence) without parsing the JSON. Props are sorted,
    list values joined with `+`, each pair cut at 48 chars; legacy rows with no stored confidence show
    the derivation default. Edge case: an edge with no props prints no braces.
    """
    props = r.props
    body = ",".join(f"{k}={'+'.join(map(str, v)) if isinstance(v, list) else v}"[:48] for k, v in sorted(props.items())) if props else ""
    conf = r.confidence_score if r.confidence_score is not None else ont.DERIVATION_CONFIDENCE.get(r.assertion, (0.5,))[0]
    return f"{r.source_ref} -{r.relation}{'{' + body + '}' if body else ''}-> {r.target_ref} {graph_infer.derivation_tag(r.assertion, conf)}"


def _csv(value) -> list[str]:
    """Split a comma list (or accept an iterable) into trimmed non-empty strings; None/"" -> []."""
    if not value:
        return []
    items = value.split(",") if isinstance(value, str) else list(value)
    return [str(x).strip() for x in items if str(x).strip()]


def query_graph(program_id: int, ref: str | None = None, depth: int = 1, direction: str = "out",
                relation: str | None = None, kind: str | None = None, limit: int = 200,
                as_of=None, include_invalid: bool = False, predicate: str | None = None,
                derivation=None, min_confidence=None, typed_only: bool = False, knowledge: bool = True) -> dict:
    """Traverse around `ref` (default: the root). direction: out | in | both | lineage.
    `lineage` returns the shortest path(s) back to the program root, walking only predicates marked
    `lineage` in the registry (chain/topology facts such as ENABLES or SATISFIES are not "parents").
    With no `ref`, lists nodes of `kind`.

    Edge filters (all optional, AND-ed): `relation`/`predicate` (aliases; comma list; any case, resolved
    through the registry so `leaks_field_from_input` finds `LEAKS_FIELD_FROM_INPUT`; an unregistered name
    matches exactly), `derivation` (comma list of observed/inferred/structural/human), `min_confidence`
    (0..1; legacy rows with no score count at their derivation default), `typed_only` (drop structural and
    provenance families, i.e. the wiki links). A non-numeric `min_confidence` raises ValueError.
    Every returned edge carries the typed view (`predicate`, `props`, `confidence`, `valid_at`, `fact`).

    Time: by default only LIVE edges are walked (not retired). `as_of` (ISO-8601 string or datetime,
    world time) shows the graph as it was then: edges valid by that instant and not yet invalidated.
    `include_invalid=True` shows everything including retired edges. An unparseable `as_of` raises
    ValueError (callers map it to HTTP 400); a naive timestamp is read as UTC."""
    when = _naive_utc(as_of) if as_of else None
    if as_of and when is None:
        raise ValueError("as_of must be an ISO-8601 timestamp")
    if when is None and not include_invalid:  # hot path: same rule as ont.edge_live(default), minus the call overhead
        visible = lambda r: r.invalid_at is None and r.expired_at is None  # noqa: E731
    else:
        visible = lambda r: ont.edge_live(r, when, include_invalid)  # noqa: E731
    wanted_rel = {ont.canonical_predicate(t) or t for t in _csv(relation) + _csv(predicate)}
    wanted_derivation = {t.lower() for t in _csv(derivation)}
    try:
        floor = float(min_confidence) if min_confidence not in (None, "") else None
        if floor is not None and not math.isfinite(floor):  # "nan" compares False with everything: it would silently pass all edges
            raise ValueError("not finite")
    except (TypeError, ValueError):
        raise ValueError("min_confidence must be a number between 0 and 1") from None
    semantic_cache: dict[str, bool] = {}

    def passes(r) -> bool:
        """Does edge row `r` pass the time, predicate, derivation, confidence and typed-only filters?"""
        if not visible(r) or (wanted_rel and r.relation not in wanted_rel):
            return False
        if wanted_derivation and r.assertion not in wanted_derivation:
            return False
        if floor is not None and (r.confidence_score if r.confidence_score is not None
                                  else ont.DERIVATION_CONFIDENCE.get(r.assertion, (0.5,))[0]) < floor:
            return False
        if typed_only:
            if r.relation not in semantic_cache:
                semantic_cache[r.relation] = ont.is_semantic(r.relation)
            return semantic_cache[r.relation]
        return True

    nodes, rels = _load(program_id)
    if ref and ref.startswith("concept:"):
        return _concept_view(program_id, nodes, ref, limit)
    if not ref:
        found = sorted((graph_entity_dict(n) for n in nodes.values() if not kind or n.kind == kind),
                       key=lambda d: -(d["metadata"].get("tier_score") or 0))[:limit]  # most promising first
        return {"nodes": found, "edges": [], "text": "\n".join(f"{_ref(n['kind'], n['canonical_key'])}  {n['label']}  {n['metadata'].get('tier', '')}" for n in found)}
    start = resolve(nodes, ref)
    if not start:
        matches = resolve_candidates(nodes, ref)
        if len(matches) > 1:
            choices = matches[:limit]
            return {"start": None, "requested_ref": ref, "ambiguous": True,
                    "match_count": len(matches), "has_more_matches": len(matches) > len(choices),
                    "nodes": [graph_entity_dict(nodes[match]) for match in choices], "edges": [],
                    "text": f"{len(matches)} nodes match {ref!r}; select one explicitly."}
        return {"error": f"no node matches {ref!r}", "nodes": [], "edges": []}
    out_adj: dict[str, list] = {}
    in_adj: dict[str, list] = {}
    for r in rels:
        if passes(r):
            out_adj.setdefault(r.source_ref, []).append(r)
            in_adj.setdefault(r.target_ref, []).append(r)
    # (neighbour, edge) steps from a node; lineage walks incoming edges only
    steps = {"out": lambda n: [(r.target_ref, r) for r in out_adj.get(n, [])],
             "in": lambda n: [(r.source_ref, r) for r in in_adj.get(n, [])]}
    steps["both"] = lambda n: steps["out"](n) + steps["in"](n)
    # lineage walks only parent->child navigation edges; typed facts (e.g. SATISFIES) are not parents
    steps["lineage"] = lambda n: [(src, r) for src, r in steps["in"](n) if ont.is_lineage(r.relation)]
    seen, via, queue = {start: 0}, {}, deque([start])
    while queue and len(seen) < limit:
        cur = queue.popleft()
        if seen[cur] >= (10**6 if direction == "lineage" else depth):
            continue
        for nxt, r in steps.get(direction, steps["out"])(cur):
            if len(seen) >= limit:
                break
            if nxt in nodes and nxt not in seen:
                seen[nxt], via[nxt] = seen[cur] + 1, r
                queue.append(nxt)
    chosen = {}
    if direction == "lineage":  # shortest chain start -> root only
        cur = next((n for n in seen if n.startswith("program:")), None)
        while cur in via:
            chosen[via[cur].id] = via[cur]
            cur = via[cur].target_ref if via[cur].source_ref == cur else via[cur].source_ref
        keep = {start, *[x for r in chosen.values() for x in (r.source_ref, r.target_ref)]}
    else:  # every edge between visited nodes
        keep = set(seen)
        chosen = {r.id: r for n in seen for _x, r in steps.get(direction, steps["out"])(n) if r.source_ref in keep and r.target_ref in keep}
    edges = list(chosen.values()) if direction == "lineage" else sorted(chosen.values(), key=lambda r: (r.source_ref, r.relation, r.target_ref))
    result = {"start": start, "nodes": [graph_entity_dict(nodes[r]) for r in keep if r in nodes], "edges": [r.to_dict() for r in edges],
              "text": "\n".join(_edge_line(r) for r in edges)}
    if knowledge and direction != "lineage":
        _with_knowledge(result)
    return result


def _with_knowledge(result: dict) -> None:
    """Append the approved-knowledge neighbourhood of the returned nodes (virtual, bounded, read-time; SQLite is untouched)."""
    from . import knowledge_overlay
    nodes, edges = knowledge_overlay.expand(result["nodes"])
    if edges:
        result["nodes"] += nodes
        result["edges"] += edges
        result["text"] = "\n".join(filter(None, [result["text"], *(f"{e['source_ref']} -[{e['predicate']} {e['derivation']}/{e['review_status']}]-> {e['target_ref']}" for e in edges)]))
        result["knowledge"] = {"virtual_nodes": len(nodes), "virtual_edges": len(edges), "source": "bb_approved_shared"}


def _concept_view(program_id: int, nodes: dict, ref: str, limit: int) -> dict:
    """Start from a shared concept: its neighbourhood plus the program entities that reference it."""
    from . import knowledge_overlay
    concept = ref.partition(":")[2]
    index = knowledge_overlay.neighbourhoods()
    if concept not in index:
        return {"error": f"no approved shared concept {concept!r}", "nodes": [], "edges": []}
    entities = [graph_entity_dict(n) for n in nodes.values() if n.kind in {"tech", "finding", "cve", "vuln"}]
    entities += [graph_entity_dict(n) for n in list(n for n in nodes.values() if n.kind == "endpoint")[:knowledge_overlay.SCAN_ENDPOINTS]]
    mine = knowledge_overlay.program_entities_for(concept, entities)[:limit]
    anchors = [(e["ref"], *ref) for e in mine for ref in knowledge_overlay.concept_refs(e) if ref[0] == concept]
    # no entity of this program references it: still show the concept's own neighbourhood
    virtual_nodes, virtual_edges = knowledge_overlay.expand_anchors(anchors or [(None, concept, None, None, None, None)], index)
    result = {"start": ref, "nodes": mine + virtual_nodes, "edges": virtual_edges,
              "knowledge": {"virtual_nodes": len(virtual_nodes), "virtual_edges": len(virtual_edges), "source": "bb_approved_shared"}}
    result["text"] = "\n".join(f"{e['source_ref']} -[{e['predicate']} {e['derivation']}/{e['review_status']}]-> {e['target_ref']}" for e in virtual_edges)
    return result


def query_chains(program_id: int, from_ref: str | None = None, outcome: str | None = None, host: str | None = None,
                 min_confidence=0, include_inferred: bool = True, max_depth: int = 6, limit: int = 5,
                 as_of=None, fmt: str = "full", budget_chars: int = 3000) -> dict:
    """Attack chains of a program: data-flow paths between endpoints/hosts that end in an outcome.

    Wraps `graph_infer.find_chains` over the cached graph (`_load`), so it never touches the DB beyond
    that one cached load. `from_ref` may be an exact ref or a unique substring (resolved like
    `query_graph`; an unknown ref simply finds nothing). `min_confidence` is compared with the chain
    SCORE (product of hop confidences x severity/10), `outcome` is a case-insensitive substring of the
    outcome label, `as_of` is world time (ISO string/datetime). Bad numbers or timestamps raise
    ValueError (callers answer HTTP 400); `max_depth` is clamped to 0..10 and `limit` to 1..50.

    `fmt="full"` returns `{count, total, truncated, chains, text}` (every hop with props and premise
    facts). `fmt="compact"` returns ONLY `{count, truncated, text, hint}` where `text` is the token-lean
    grammar cut to `budget_chars` (500..8000), for agents. `count` is the chains returned, `total` how
    many matched before `limit`. Retired, rejected and quarantined edges never appear in a chain.
    """
    when = _naive_utc(as_of) if as_of else None
    if as_of and when is None:
        raise ValueError("as_of must be an ISO-8601 timestamp")
    if fmt not in ("full", "compact"):
        raise ValueError("fmt must be full or compact")
    try:
        floor, depth = float(min_confidence or 0), int(max_depth)
        cap, budget = int(limit), int(budget_chars)
        if not math.isfinite(floor):  # "nan" would drop every chain without saying why
            raise ValueError("not finite")
    except (TypeError, ValueError):
        raise ValueError("min_confidence must be a number and max_depth, limit and budget_chars integers") from None
    nodes, rels = _load(program_id)
    start = (resolve(nodes, from_ref) or from_ref) if from_ref else None
    cap = max(1, min(cap, graph_infer.CHAIN_MAX_FOUND))
    found, cut = graph_infer.find_chains(rels, nodes, from_ref=start, outcome=outcome, host=host, min_confidence=floor,
                                         include_inferred=bool(include_inferred), max_depth=max(0, min(depth, 10)),
                                         limit=graph_infer.CHAIN_MAX_FOUND, as_of=when)
    chains, more = found[:cap], max(0, len(found) - cap)
    text, over = graph_infer.render_chains_text(chains, more, max(500, min(budget, 8000)))
    truncated = cut or over or bool(more)
    if fmt == "compact":
        return {"count": len(chains), "truncated": truncated, "text": text,
                "hint": "inferred hops are guesses: replay the cited HTTP pair before reporting; fmt=full shows props and premises; "
                        "mode=ontology lists the predicates"}
    return {"count": len(chains), "total": len(found), "truncated": truncated, "chains": chains, "text": text}


# ── request-argument helpers shared by the API route, the portal route and (via them) MCP/CLI ──────
GRAPH_MODES = ("neighbors", "chains", "ontology")


def _flag(value, default: bool = False) -> bool:
    """Parse a query-string boolean: 1/true/yes/on -> True, 0/false/no/off -> False, absent/blank -> `default`."""
    if value is None or str(value).strip() == "":
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def graph_mode(args) -> str:
    """Validated `mode` of a graph request (neighbors default | chains | ontology); ValueError (-> HTTP 400) otherwise."""
    mode = (args.get("mode") or "neighbors").strip().lower()
    if mode not in GRAPH_MODES:
        raise ValueError(f"mode must be one of {', '.join(GRAPH_MODES)}")
    return mode


def neighbor_filters(args) -> dict:
    """The optional edge filters of a neighbours request as `query_graph` keyword arguments.

    Passes strings through untouched (query_graph validates `as_of` / `min_confidence` and raises
    ValueError); `include_invalid` and `typed_only` are parsed as booleans (default off).
    """
    return {"predicate": args.get("predicate") or None, "derivation": args.get("derivation") or None,
            "min_confidence": args.get("min_confidence") or None, "as_of": args.get("as_of") or None,
            "include_invalid": _flag(args.get("include_invalid")), "typed_only": _flag(args.get("typed_only")),
            "knowledge": str(args.get("knowledge", "1")).lower() not in {"0", "false", "no", "off"}}


def chains_from_args(program_id: int, args) -> dict:
    """Run `query_chains` from query-string args (from_ref, outcome, host, min_confidence, include_inferred,
    max_depth, limit, as_of, fmt, budget_chars), applying their defaults. ValueError on a bad value."""
    return query_chains(program_id, from_ref=args.get("from_ref") or None, outcome=args.get("outcome") or None,
                        host=args.get("host") or None, min_confidence=args.get("min_confidence") or 0,
                        include_inferred=_flag(args.get("include_inferred"), True), max_depth=args.get("max_depth", 6),
                        limit=args.get("limit", 5), as_of=args.get("as_of") or None,
                        fmt=args.get("fmt") or "full", budget_chars=args.get("budget_chars", 3000))


def load_entities(program_id: int, refs) -> dict:
    """`{ref: entity dict}` for just the given refs (an id lookup, never a full-table load).

    Why: the portal kind filter used to load EVERY TargetEntity of the program (hundreds of thousands
    of rows) to pick a few hundred. Entity ids are deterministic (`ent_` + sha1(program_id + ref)), so
    the needed rows are fetched by primary key. Unknown refs are simply absent from the result.
    """
    refs = list(refs)
    if not refs:
        return {}
    ids = [f"ent_{hashlib.sha1((str(program_id) + ref).encode()).hexdigest()[:32]}" for ref in refs]
    return {_ref(n.kind, n.canonical_key): graph_entity_dict(n)
            for n in TargetEntity.query.filter(TargetEntity.program_id == program_id, TargetEntity.id.in_(ids)).all()}
