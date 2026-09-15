"""Pattern Intelligence service: trusted target projection, matching, and durable results."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from . import db
from . import pattern_compiler
from .pattern_composition import compose_patterns as compose_plan
from .pattern_matching import TargetEdge, TargetNode, match_pattern, normalize_target
from .pattern_projection import render_projection
from .pattern_schema import EDGE_RELATIONS, NODE_KINDS
from .models import (
    Asset, Artifact, CoverageCheck, Endpoint, Finding, Hypothesis, Identity, Observation,
    PatternDefinition, PatternInstance, PatternInstanceBinding, PatternInstanceEvidence,
    PatternProposal, PatternRegistryState, PatternTerm, Program, ReconEntry, TargetEntity,
    TargetRelationship,
)


class PatternServiceError(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc)


def _definition(pattern_id):
    result = pattern_compiler.get_definition(pattern_id)
    if result is None:
        raise PatternServiceError(f"unknown Pattern: {pattern_id}")
    return result


def get_pattern(pattern_id, view="recognition"):
    return render_projection(_definition(pattern_id), view=view)


def find_patterns(*, status=None, maturity=None, facet=None, tag=None, limit=50, view="recognition"):
    rows = pattern_compiler.list_definitions(status, maturity, facet, tag, min(max(int(limit), 1), 200))
    return [render_projection(pattern_compiler.get_definition(row["pattern_id"]), view=view) for row in rows]


def _program_data(program):
    assets = Asset.query.filter_by(program_id=program.id, active=True).all()
    asset_ids = [item.id for item in assets]
    endpoints = Endpoint.query.filter(Endpoint.asset_id.in_(asset_ids)).all() if asset_ids else []
    observations = Observation.query.filter_by(program_id=program.id).all()
    return {
        "program": program.to_dict(),
        "assets": [item.to_dict() for item in assets],
        "endpoints": [item.to_dict() for item in endpoints],
        "observations": [item.to_dict() for item in observations],
        "fields": {
            "program": {"field": program.field, "tech_stack": program.tech_stack},
            "assets": [item.to_dict() for item in assets],
            "endpoints": [item.to_dict() for item in endpoints],
            "observations": [item.to_dict() for item in observations],
        },
    }


def _target_ref(program_id, ref):
    """Resolve a typed reference and enforce program ownership."""
    if not isinstance(ref, str) or ":" not in ref:
        raise PatternServiceError(f"invalid typed reference: {ref!r}")
    kind, raw_id = ref.split(":", 1)
    models = {
        "asset": (Asset, lambda row: row.program_id),
        "endpoint": (Endpoint, lambda row: row.asset.program_id),
        "identity": (Identity, lambda row: row.program_id),
        "observation": (Observation, lambda row: row.program_id),
        "hypothesis": (Hypothesis, lambda row: row.program_id),
        "finding": (Finding, lambda row: row.program_id),
        "recon": (ReconEntry, lambda row: row.program_id),
        "artifact": (Artifact, lambda row: row.program_id),
        "coverage": (CoverageCheck, lambda row: row.endpoint.asset.program_id),
        "entity": (TargetEntity, lambda row: row.program_id),
    }
    if kind not in models:
        raise PatternServiceError(f"unsupported typed reference kind: {kind}")
    model, owner = models[kind]
    try:
        key = int(raw_id) if model is not TargetEntity else raw_id
    except ValueError as exc:
        raise PatternServiceError(f"invalid typed reference: {ref}") from exc
    row = db.session.get(model, key)
    if row is None or owner(row) != program_id:
        raise PatternServiceError(f"typed reference does not belong to program {program_id}: {ref}")
    return row


def _target_view(program, supplied_signals=None):
    allowed = {value for (value,) in db.session.query(PatternTerm.value).filter(
        PatternTerm.term_type.in_(["signal_required", "signal_optional", "signal_negative"])
    )}
    data = _program_data(program)
    target = normalize_target(data, allowed)

    assets = Asset.query.filter_by(program_id=program.id, active=True).all()
    for asset in assets:
        kind = "component" if asset.kind in {"mobile_app", "binary", "source_repo", "repo"} else "service"
        target.nodes[f"asset:{asset.id}"] = TargetNode(f"asset:{asset.id}", kind, source_ref=f"asset:{asset.id}")
        for endpoint in asset.endpoints:
            target.nodes[f"endpoint:{endpoint.id}"] = TargetNode(
                f"endpoint:{endpoint.id}", "endpoint", source_ref=f"endpoint:{endpoint.id}"
            )
            target.edges.append(TargetEdge(f"asset:{asset.id}", "contains", f"endpoint:{endpoint.id}"))
    for identity in Identity.query.filter_by(program_id=program.id).all():
        target.nodes[f"identity:{identity.id}"] = TargetNode(
            f"identity:{identity.id}", "actor", source_ref=f"identity:{identity.id}"
        )
    for entity in TargetEntity.query.filter_by(program_id=program.id).all():
        target.nodes[f"entity:{entity.id}"] = TargetNode(
            f"entity:{entity.id}", entity.kind, entity.assertion, entity.source_ref
        )
    for relation in TargetRelationship.query.filter_by(program_id=program.id).all():
        target.edges.append(TargetEdge(
            relation.source_ref, relation.relation, relation.target_ref,
            relation.assertion, relation.evidence_ref,
        ))

    for item in supplied_signals or []:
        if isinstance(item, str):
            signal, assertion, source_ref = item, "inferred", None
        elif isinstance(item, dict):
            signal = item.get("id")
            assertion = item.get("assertion", "inferred")
            source_ref = item.get("source_ref")
        else:
            raise PatternServiceError("signals must contain strings or objects")
        if signal not in allowed:
            raise PatternServiceError(f"unknown normalized signal: {signal}")
        if assertion not in {"observed", "confirmed", "inferred", "predicted"}:
            raise PatternServiceError(f"invalid assertion: {assertion}")
        if assertion in {"observed", "confirmed"}:
            if not source_ref:
                raise PatternServiceError(f"trusted signal requires source_ref: {signal}")
            _target_ref(program.id, source_ref)
        elif source_ref:
            _target_ref(program.id, source_ref)
        target.add_signal(signal, assertion=assertion, source_ref=source_ref)
    return target


def _record_instance(program_id, definition, trace, generation):
    old = PatternInstance.query.filter_by(program_id=program_id, pattern_id=definition["pattern_id"]).all()
    for item in old:
        if item.pattern_spec_hash != definition["spec_hash"] and item.state == "candidate" and not item.evidence:
            item.state = "stale"
    instance = PatternInstance.query.filter_by(
        program_id=program_id, pattern_id=definition["pattern_id"], pattern_spec_hash=definition["spec_hash"]
    ).first()
    if instance is None:
        instance = PatternInstance(
            program_id=program_id, pattern_id=definition["pattern_id"],
            pattern_version=definition["version"], pattern_spec_hash=definition["spec_hash"],
        )
        db.session.add(instance)
        db.session.flush()
    if instance.state != "confirmed":
        instance.registry_generation = generation
        instance.state = "candidate"
        instance.match_score = trace["score"]
        instance.confidence = trace["confidence"]
        instance.matcher_version = trace["matcher_version"]
        instance.trace = trace
        instance.evaluated_at = _now()
        existing_bindings = {item.pattern_node_key: item for item in instance.bindings}
        current_bindings = trace.get("graph", {}).get("bindings", {})
        for node_key, item in existing_bindings.items():
            if node_key not in current_bindings:
                db.session.delete(item)
        for node_key, target_ref in current_bindings.items():
            if node_key in existing_bindings:
                existing_bindings[node_key].target_ref = target_ref
            else:
                instance.bindings.append(PatternInstanceBinding(pattern_node_key=node_key, target_ref=target_ref))
    known = {(item.source_ref, item.effect) for item in instance.evidence}
    for refs in trace.get("sources", {}).values():
        for source_ref in refs:
            if (source_ref, "supports") not in known:
                instance.evidence.append(PatternInstanceEvidence(source_ref=source_ref, effect="supports"))
                known.add((source_ref, "supports"))
    return instance


def match_patterns(program_id, signals=None, limit=10, explain=True):
    program = db.session.get(Program, program_id)
    if program is None:
        raise PatternServiceError(f"unknown program: {program_id}")
    target = _target_view(program, signals)
    candidate_rows = pattern_compiler.candidates_by_signals(target.signals, limit=100)
    candidate_ids = [row["pattern_id"] for row in candidate_rows]
    state = db.session.get(PatternRegistryState, 1)
    generation = state.registry_generation if state else 0
    results = []
    for pattern_id in candidate_ids:
        definition = pattern_compiler.get_definition(pattern_id)
        if not definition or definition["status"] != "active":
            continue
        trace = match_pattern(definition, target)
        if trace["status"] == "rejected":
            continue
        instance = _record_instance(program_id, definition, trace, generation)
        projection = render_projection(definition, trace=trace)
        projection["instance_id"] = instance.id
        if explain:
            projection["trace"] = trace
        results.append(projection)
    results.sort(key=lambda item: (-item.get("score", 0), item["pattern_id"]))
    db.session.commit()
    return {"program_id": program_id, "registry_generation": generation, "matches": results[:min(max(int(limit), 1), 50)]}


def compose_patterns(program_id, pattern_ids, *, capabilities=None, operator_approved=False):
    if db.session.get(Program, program_id) is None:
        raise PatternServiceError(f"unknown program: {program_id}")
    definitions = {}
    for pattern_id in pattern_compiler.expand_dependencies(pattern_ids):
        definitions[pattern_id] = _definition(pattern_id)
    return compose_plan(definitions, pattern_ids, capabilities=set(capabilities or []),
                        operator_approved=bool(operator_approved))


def list_pattern_instances(program_id, *, state=None, limit=50):
    query = PatternInstance.query.filter_by(program_id=program_id)
    if state:
        query = query.filter_by(state=state)
    return [item.to_dict() for item in query.order_by(PatternInstance.evaluated_at.desc()).limit(min(int(limit), 200))]


def get_match_trace(program_id, instance_id):
    item = PatternInstance.query.filter_by(id=instance_id, program_id=program_id).first()
    if item is None:
        raise PatternServiceError(f"unknown Pattern instance: {instance_id}")
    return item.to_dict(include_trace=True)


def set_instance_state(program_id, instance_id, state):
    if state not in {"candidate", "confirmed", "rejected"}:
        raise PatternServiceError("state must be candidate, confirmed, or rejected")
    item = PatternInstance.query.filter_by(id=instance_id, program_id=program_id).first()
    if item is None:
        raise PatternServiceError(f"unknown Pattern instance: {instance_id}")
    item.state = state
    item.confirmed_at = _now() if state == "confirmed" else None
    db.session.commit()
    return item.to_dict()


def propose_pattern_change(program_id, source_refs, proposal, created_by="manual"):
    if db.session.get(Program, program_id) is None:
        raise PatternServiceError(f"unknown program: {program_id}")
    if not isinstance(source_refs, list) or not source_refs:
        raise PatternServiceError("source_refs must be a non-empty list")
    if not isinstance(proposal, dict) or not proposal:
        raise PatternServiceError("proposal must be a non-empty object")
    if created_by not in {"claude", "codex", "opencode", "manual"}:
        raise PatternServiceError("created_by must identify the calling provider")
    for ref in source_refs:
        _target_ref(program_id, ref)
    canonical = json.dumps({"source_refs": sorted(source_refs), "proposal": proposal}, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    item = PatternProposal.query.filter_by(program_id=program_id, dedup_hash=digest).first()
    if item is None:
        item = PatternProposal(program_id=program_id, dedup_hash=digest, created_by=created_by)
        item.source_refs = sorted(source_refs)
        item.proposal = proposal
        db.session.add(item)
        db.session.commit()
    return item.to_dict()


def add_target_entity(program_id, data):
    if db.session.get(Program, program_id) is None:
        raise PatternServiceError(f"unknown program: {program_id}")
    if data.get("kind") not in NODE_KINDS:
        raise PatternServiceError(f"kind must be one of {NODE_KINDS}")
    if data.get("assertion", "observed") not in {"observed", "confirmed", "inferred", "predicted"}:
        raise PatternServiceError("invalid assertion")
    if data.get("source_ref"):
        _target_ref(program_id, data["source_ref"])
    item = TargetEntity.query.filter_by(
        program_id=program_id, kind=data["kind"], canonical_key=data["canonical_key"]
    ).first() or TargetEntity(program_id=program_id, kind=data["kind"], canonical_key=data["canonical_key"])
    item.label = data.get("label") or data["canonical_key"]
    item.assertion = data.get("assertion", "observed")
    item.source_ref = data.get("source_ref")
    item.details = data.get("metadata") or {}
    db.session.add(item)
    db.session.commit()
    return item.to_dict()


def add_target_relationship(program_id, data):
    if data.get("relation") not in EDGE_RELATIONS:
        raise PatternServiceError(f"relation must be one of {EDGE_RELATIONS}")
    if data.get("assertion", "observed") not in {"observed", "confirmed", "inferred", "predicted"}:
        raise PatternServiceError("invalid assertion")
    for ref in (data.get("source_ref"), data.get("target_ref")):
        _target_ref(program_id, ref)
    if data.get("evidence_ref"):
        _target_ref(program_id, data["evidence_ref"])
    item = TargetRelationship.query.filter_by(
        program_id=program_id, source_ref=data["source_ref"], relation=data["relation"],
        target_ref=data["target_ref"],
    ).first() or TargetRelationship(program_id=program_id, source_ref=data["source_ref"],
                                    relation=data["relation"], target_ref=data["target_ref"])
    item.assertion = data.get("assertion", "observed")
    item.evidence_ref = data.get("evidence_ref")
    db.session.add(item)
    db.session.commit()
    return item.to_dict()
