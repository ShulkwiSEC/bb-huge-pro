import json
import mimetypes
import os
import glob
import re
from pathlib import Path
import signal
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Blueprint, current_app, jsonify, request, send_file
from werkzeug.utils import secure_filename

from .. import db
from .. import mailclient
from ..models import (
    AGENTS,
    ASSET_ENVIRONMENTS,
    ASSET_KINDS,
    AUTH_SESSION_STATUSES,
    AUTH_SESSION_TYPES,
    CONFIDENCE_LEVELS,
    COVERAGE_STATUSES,
    ENDPOINT_PROTOCOLS,
    FIELDS,
    HYPOTHESIS_STATUSES,
    IDENTITY_PROVIDERS,
    IDENTITY_STATUSES,
    INBOX_KINDS,
    INBOX_PRIORITIES,
    INBOX_STATUSES,
    OBSERVATION_CATEGORIES,
    OBSERVATION_STATUSES,
    OBSERVATION_PRIORITIES,
    AgentSession,
    RuntimeEvent,
    AGENT_SESSION_STATUSES,
    AGENT_BACKENDS,
    PLATFORMS,
    RECON_CATEGORIES,
    SEVERITIES,
    STATUSES,
    WEBHOOK_EVENTS,
    Asset,
    AuthSession,
    Artifact,
    Endpoint,
    Finding,
    Hypothesis,
    Identity,
    InboxMessage,
    Note,
    Observation,
    Program,
    ReconEntry,
    TargetContext,
    Credential,
    CoverageCheck,
    AlertRule,
    ReportDraft,
)
api_bp = Blueprint("api", __name__)


def api_key_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        key = request.headers.get("X-Dev-Key") or request.args.get("dev_key") or ""
        if key != current_app.config["DEV_KEY"]:
            return jsonify({"error": "Unauthorized"}), 401
        return f(*args, **kwargs)

    return decorated


def _parse_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_datetime(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        normalized = value.replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(normalized)
        except ValueError:
            return None
    return None


def _json_text(value):
    if value is None or value == "":
        return None
    if isinstance(value, str):
        try:
            json.loads(value)
            return value
        except Exception:
            return json.dumps({"raw": value})
    return json.dumps(value)


def _limit_arg(default=50, max_limit=200):
    return min(int(request.args.get("limit", default)), max_limit)


def _parse_id_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        return [int(x.strip()) for x in value.split(",") if x.strip().isdigit()]
    return []


def _validate_choice(value, allowed, field_name):
    if value not in allowed:
        return jsonify({"error": f"{field_name} must be one of {allowed}"}), 400
    return None


def _check_alert_rules(event: str, payload: dict, program_id: int = None):
    """Match alert rules against an event. Called from endpoints after state changes."""
    query = AlertRule.query.filter_by(active=True, trigger_event=event)
    if program_id:
        query = query.filter(db.or_(AlertRule.program_id == program_id, AlertRule.program_id.is_(None)))
    rules = query.all()
    for rule in rules:
        if rule.filter_expression:
            if rule.filter_expression not in json.dumps(payload, default=str):
                continue
        rule.last_fired_at = datetime.now(timezone.utc)
        _save()
    return rules


def _validate_from_data(data, field, allowed, name=None):
    value = data.get(field) if isinstance(data, dict) else data
    if value is not None and value not in allowed:
        return jsonify({"error": f"{name or field} must be one of {allowed}"}), 400
    return None


def _apply_fields(obj, data, fields):
    for field in fields:
        if field in data:
            setattr(obj, field, data[field])


def _require_fields(data, *fields):
    for field in fields:
        if not data.get(field):
            return jsonify({"error": f"{field} is required"}), 400
    return None


def _check_ownership(item, program_id, label):
    if item.program_id and item.program_id != program_id:
        return jsonify({"error": f"{label} does not belong to this program"}), 400
    return None


def _touch(obj):
    obj.updated_at = datetime.now(timezone.utc)


def _save(obj=None):
    if obj is not None:
        db.session.add(obj)
    db.session.commit()


def _require_program(pid):
    Program.query.get_or_404(pid)


def _refresh_program_secrets(pid):
    """Rewrite the workspace secrets.md mirror after an identity/session change.
    The DB commit already succeeded; a filesystem hiccup here must not 500 it."""
    from ..workspaces import write_program_secrets
    program = Program.query.get(pid)
    if program is None:
        return
    try:
        write_program_secrets(program)
    except Exception:  # noqa: BLE001 - mirror is best-effort
        current_app.logger.exception("failed to refresh secrets.md for program %s", pid)


def _finding_summary(finding):
    return {
        "id": finding.id,
        "title": finding.title,
        "target": finding.target,
        "severity": finding.severity,
        "status": finding.status,
        "agent": finding.agent,
        "cwe": finding.cwe,
        "confidence": finding.confidence,
        "created_at": finding.created_at.isoformat() if finding.created_at else None,
        "updated_at": finding.updated_at.isoformat() if finding.updated_at else None,
    }


def _observation_summary(observation):
    return {
        "id": observation.id,
        "title": observation.title,
        "category": observation.category,
        "status": observation.status,
        "agent": observation.agent,
        "confidence": observation.confidence,
        "source_tool": observation.source_tool,
        "created_at": observation.created_at.isoformat()
        if observation.created_at
        else None,
        "updated_at": observation.updated_at.isoformat()
        if observation.updated_at
        else None,
    }


def _hypothesis_summary(hypothesis):
    return {
        "id": hypothesis.id,
        "title": hypothesis.title,
        "weakness_hint": hypothesis.weakness_hint,
        "cwe": hypothesis.cwe,
        "severity_hint": hypothesis.severity_hint,
        "status": hypothesis.status,
        "agent": hypothesis.agent,
        "confidence": hypothesis.confidence,
        "created_at": hypothesis.created_at.isoformat()
        if hypothesis.created_at
        else None,
        "updated_at": hypothesis.updated_at.isoformat()
        if hypothesis.updated_at
        else None,
    }


def _tokenize(value):
    if not value:
        return set()
    tokens = []
    current = []
    for char in value.lower():
        if char.isalnum():
            current.append(char)
            continue
        if current:
            tokens.append("".join(current))
            current = []
    if current:
        tokens.append("".join(current))
    return {token for token in tokens if len(token) >= 3}


def _derive_target_from_hypothesis(hypothesis):
    return hypothesis.program.name


def _similarity_score(candidate, query):
    score = 0
    reasons = []

    title_tokens = _tokenize(query.get("title"))
    candidate_title_tokens = _tokenize(candidate.get("title"))
    if title_tokens and candidate_title_tokens:
        overlap = len(title_tokens & candidate_title_tokens)
        if overlap:
            score += min(overlap * 12, 36)
            reasons.append(f"title token overlap={overlap}")

    query_cwe = (query.get("cwe") or "").strip().lower()
    candidate_cwe = (candidate.get("cwe") or "").strip().lower()
    if query_cwe and candidate_cwe and query_cwe == candidate_cwe:
        score += 35
        reasons.append("same cwe")

    query_field = (query.get("field") or "").strip().lower()
    candidate_field = (candidate.get("field") or "").strip().lower()
    if query_field and candidate_field and query_field == candidate_field:
        score += 15
        reasons.append("same field")

    query_target = (query.get("target") or "").strip().lower()
    candidate_target = (candidate.get("target") or candidate.get("program_name") or "").strip().lower()
    if query_target and candidate_target:
        if query_target == candidate_target:
            score += 30
            reasons.append("same target")
        elif query_target in candidate_target or candidate_target in query_target:
            score += 18
            reasons.append("target partial match")

    query_desc_tokens = _tokenize(query.get("description"))
    candidate_desc_tokens = _tokenize(candidate.get("description") or candidate.get("summary"))
    if query_desc_tokens and candidate_desc_tokens:
        overlap = len(query_desc_tokens & candidate_desc_tokens)
        if overlap:
            score += min(overlap * 5, 20)
            reasons.append(f"description token overlap={overlap}")

    return score, reasons


def _top_duplicate_hotspots(program_id):
    by_cwe = (
        db.session.query(Finding.cwe, db.func.count(Finding.id))
        .filter(Finding.program_id == program_id, Finding.cwe.isnot(None))
        .group_by(Finding.cwe)
        .order_by(db.func.count(Finding.id).desc())
        .limit(5)
        .all()
    )
    by_target = (
        db.session.query(Finding.target, db.func.count(Finding.id))
        .filter(Finding.program_id == program_id)
        .group_by(Finding.target)
        .order_by(db.func.count(Finding.id).desc())
        .limit(5)
        .all()
    )
    return {
        "by_cwe": [{"cwe": cwe, "count": count} for cwe, count in by_cwe if cwe],
        "by_target": [
            {"target": target, "count": count} for target, count in by_target if target
        ],
    }


@api_bp.get("/config")
@api_key_required
def get_config():
    return jsonify({
        "default_agent": current_app.config.get("DEFAULT_AGENT", "gemini-cli"),
        "version": "2.0",
        "features": {
            "batch_assets": True,
            "credential_vault": True,
            "identity_vault": True,
            "session_resume": True,
            "finding_chaining": True,
            "alert_rules": True,
            "scope_versioning": True,
            "report_drafts": True,
        }
    })


@api_bp.get("/stats")
@api_key_required
def get_stats():
    field_filter = request.args.get("field", "").strip()
    agent_cost_usd = db.session.query(db.func.coalesce(db.func.sum(AgentSession.total_cost_usd), 0.0)).scalar()

    if field_filter:
        base = Finding.query.filter_by(field=field_filter)
        sev = {s: base.filter_by(severity=s).count() for s in SEVERITIES}
        sta = {s: base.filter_by(status=s).count() for s in STATUSES}
        agt = {a: base.filter_by(agent=a).count() for a in AGENTS}
        by_field = {
            field_filter: {
                "total": base.count(),
                "by_severity": sev,
                "by_status": sta,
            }
        }
        return jsonify(
            {
                "total": base.count(),
                "by_severity": sev,
                "by_status": sta,
                "by_agent": agt,
                "by_field": by_field,
                "agent_cost_usd": agent_cost_usd,
            }
        )
    else:
        sev = {s: Finding.query.filter_by(severity=s).count() for s in SEVERITIES}
        sta = {s: Finding.query.filter_by(status=s).count() for s in STATUSES}
        agt = {a: Finding.query.filter_by(agent=a).count() for a in AGENTS}
        by_field = {
            f: {
                "total": Finding.query.filter_by(field=f).count(),
                "by_severity": {s: Finding.query.filter_by(field=f, severity=s).count() for s in SEVERITIES},
                "by_status": {s: Finding.query.filter_by(field=f, status=s).count() for s in STATUSES},
            }
            for f in FIELDS
        }
        return jsonify(
            {
                "total": Finding.query.count(),
                "by_severity": sev,
                "by_status": sta,
                "by_agent": agt,
                "by_field": by_field,
                "agent_cost_usd": agent_cost_usd,
            }
        )


@api_bp.get("/metrics/autonomy")
@api_key_required
def autonomy_metrics():
    observations = Observation.query.count()
    hypotheses = Hypothesis.query.count()
    confirmed = Finding.query.filter_by(status="confirmed").count()
    hot_confirmed = (
        db.session.query(Finding.id)
        .join(Hypothesis, Finding.hypothesis_id == Hypothesis.id)
        .join(Observation, Hypothesis.observation_id == Observation.id)
        .filter(Finding.status == "confirmed", Observation.priority == "hot")
        .count()
    )
    total_cost = sum(float(session.total_cost_usd or 0) for session in AgentSession.query.all())
    return jsonify({
        "observations": observations,
        "hypotheses": hypotheses,
        "confirmed_findings": confirmed,
        "signal_to_finding_rate": confirmed / observations if observations else None,
        "prioritization_hit_rate": hot_confirmed / confirmed if confirmed else None,
        "cost_per_confirmed_finding_usd": total_cost / confirmed if confirmed else None,
    })


@api_bp.get("/findings")
@api_key_required
def list_findings():
    q = request.args.get("q", "").strip()
    severity = request.args.get("severity", "")
    status = request.args.get("status", "")
    agent = request.args.get("agent", "")
    field = request.args.get("field", "")
    program_id = request.args.get("program_id", type=int)
    cwe = request.args.get("cwe", "").strip()
    tag = request.args.get("tag", "").strip()
    created_after = request.args.get("created_after", "").strip()
    created_before = request.args.get("created_before", "").strip()
    limit = _limit_arg()
    offset = int(request.args.get("offset", 0))

    query = Finding.query
    if q:
        like = f"%{q}%"
        query = query.filter(
            db.or_(
                Finding.title.ilike(like),
                Finding.target.ilike(like),
                Finding.description.ilike(like),
            )
        )
    if severity:
        query = query.filter_by(severity=severity)
    if status:
        query = query.filter_by(status=status)
    if agent:
        query = query.filter_by(agent=agent)
    if field:
        query = query.filter_by(field=field)
    if program_id:
        query = query.filter_by(program_id=program_id)
    if cwe:
        query = query.filter(Finding.cwe.ilike(f"%{cwe}%"))
    if tag:
        query = query.filter(Finding._tags.ilike(f'%"{tag}"%'))
    if created_after:
        after_dt = _parse_datetime(created_after)
        if after_dt:
            query = query.filter(Finding.created_at >= after_dt)
    if created_before:
        before_dt = _parse_datetime(created_before)
        if before_dt:
            query = query.filter(Finding.created_at <= before_dt)

    total = query.count()
    findings = (
        query.order_by(Finding.created_at.desc()).offset(offset).limit(limit).all()
    )
    return jsonify(
        {
            "total": total,
            "offset": offset,
            "limit": limit,
            "findings": [finding.to_dict() for finding in findings],
        }
    )


@api_bp.get("/findings/<int:fid>")
@api_key_required
def get_finding(fid):
    return jsonify(Finding.query.get_or_404(fid).to_dict())


@api_bp.post("/findings")
@api_key_required
def create_finding():
    data = request.get_json(force=True) or {}

    err = _require_fields(data, "title", "target")
    if err:
        return err

    severity = data.get("severity", "medium")
    err = _validate_from_data(severity, "severity", SEVERITIES)
    if err:
        return err

    status = data.get("status", "discovered")
    err = _validate_from_data(status, "status", STATUSES)
    if err:
        return err

    confidence = data.get("confidence", "high")
    err = _validate_from_data(confidence, "confidence", CONFIDENCE_LEVELS)
    if err:
        return err

    field = data.get("field", "web")
    err = _validate_from_data(field, "field", FIELDS)
    if err:
        return err

    hypothesis_id = data.get("hypothesis_id")
    if hypothesis_id:
        Hypothesis.query.get_or_404(hypothesis_id)

    finding = Finding(
        title=data["title"].strip(),
        target=data["target"].strip(),
        platform=data.get("platform", "private"),
        field=field,
        severity=severity,
        status=status,
        agent=data.get("agent", "manual"),
        cwe=data.get("cwe") or None,
        cvss=_parse_float(data.get("cvss")),
        confidence=confidence,
        description=data.get("description", ""),
        poc=data.get("poc", ""),
        program_id=data.get("program_id") or None,
        hypothesis_id=hypothesis_id or None,
        related_finding_ids=_parse_id_list(data.get("related_finding_ids")),
        tags=data.get("tags", []),
    )
    _save(finding)
    return jsonify(finding.to_dict()), 201


@api_bp.patch("/findings/<int:fid>")
@api_key_required
def update_finding(fid):
    finding = Finding.query.get_or_404(fid)
    data = request.get_json(force=True) or {}
    previous_status = finding.status

    _apply_fields(finding, data, [
        "title", "target", "platform", "field", "agent", "cwe",
        "description", "poc", "program_id",
    ])

    if "hypothesis_id" in data:
        hypothesis_id = data["hypothesis_id"]
        if hypothesis_id:
            Hypothesis.query.get_or_404(hypothesis_id)
        finding.hypothesis_id = hypothesis_id or None

    for field, allowed in [
        ("severity", SEVERITIES),
        ("status", STATUSES),
        ("confidence", CONFIDENCE_LEVELS),
    ]:
        if field in data:
            err = _validate_from_data(data, field, allowed)
            if err:
                return err
            setattr(finding, field, data[field])

    if "cvss" in data:
        finding.cvss = _parse_float(data["cvss"])

    if "related_finding_ids" in data:
        finding.related_finding_ids = _parse_id_list(data["related_finding_ids"])

    if "tags" in data:
        finding.tags = data["tags"]
    if "add_tags" in data:
        add = data["add_tags"] if isinstance(data["add_tags"], list) else [data["add_tags"]]
        current = finding.tags
        for t in add:
            t = t.strip() if isinstance(t, str) else t
            if t and t not in current:
                current.append(t)
        finding.tags = current
    if "remove_tags" in data:
        remove = data["remove_tags"] if isinstance(data["remove_tags"], list) else [data["remove_tags"]]
        finding.tags = [t for t in finding.tags if t not in remove]

    _touch(finding)
    _save()
    if finding.program_id and finding.status == "confirmed" and previous_status != "confirmed":
        checks = data.get("validation_checks") or []
        _record_runtime_event(Program.query.get(finding.program_id), "validation", "confirmed", {
            "finding_id": finding.id, "passed": checks,
            "completion_ready": bool(checks),
        })
    return jsonify(finding.to_dict())


@api_bp.patch("/findings/<int:fid>/status")
@api_key_required
def update_status(fid):
    finding = Finding.query.get_or_404(fid)
    data = request.get_json(force=True) or {}
    new_status = data.get("status")
    err = _validate_from_data(new_status, "status", STATUSES)
    if err:
        return err
    finding.status = new_status
    _touch(finding)
    _save()
    return jsonify({"id": finding.id, "status": finding.status})


@api_bp.delete("/findings/<int:fid>")
@api_key_required
def delete_finding(fid):
    finding = Finding.query.get_or_404(fid)
    db.session.delete(finding)
    _save()
    return jsonify({"deleted": fid})


@api_bp.post("/artifacts")
@api_key_required
def upload_artifact():
    data = request.get_json(force=True) or {}
    filename = data.get("filename")
    content_b64 = data.get("content")
    if not filename or not content_b64:
        return jsonify({"error": "filename and content (base64) are required"}), 400
    import base64
    try:
        content = base64.b64decode(content_b64, validate=True)
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid base64 content"}), 400

    original = secure_filename(filename)
    if not original:
        return jsonify({"error": "Invalid filename"}), 400
    suffix = os.path.splitext(original)[1]
    stored = f"{uuid.uuid4().hex}{suffix}"
    dest = os.path.join(current_app.config["UPLOAD_FOLDER"], stored)
    with open(dest, "wb") as file_out:
        file_out.write(content)

    links = {}
    program_id = data.get("program_id")
    for key, model in (
        ("finding_id", Finding),
        ("hypothesis_id", Hypothesis),
        ("observation_id", Observation),
    ):
        if not data.get(key):
            continue
        parent = model.query.get_or_404(data[key])
        if program_id and parent.program_id != program_id:
            os.remove(dest)
            return jsonify({"error": f"{key} does not belong to program_id"}), 400
        program_id = parent.program_id
        links[key] = parent.id
    if not program_id:
        os.remove(dest)
        return jsonify({"error": "program_id or a linked record id is required"}), 400
    _require_program(program_id)

    artifact = Artifact(
        program_id=program_id,
        filename=stored,
        original_name=original,
        path=dest,
        media_type=data.get("media_type") or mimetypes.guess_type(original)[0],
        description=data.get("description", ""),
        source_tool=data.get("source_tool"),
        **links,
    )
    _save(artifact)
    _record_runtime_event(
        Program.query.get(program_id), "artifact", artifact.media_type,
        {"artifact_id": artifact.id, "name": artifact.original_name, "size": len(content)},
    )
    return jsonify(artifact.to_dict()), 201


@api_bp.get("/enums")
@api_key_required
def get_enums():
    return jsonify(
        {
            "severities": SEVERITIES,
            "statuses": STATUSES,
            "agents": AGENTS,
            "platforms": PLATFORMS,
            "recon_categories": RECON_CATEGORIES,
            "webhook_events": WEBHOOK_EVENTS,
            "confidence_levels": CONFIDENCE_LEVELS,
            "observation_categories": OBSERVATION_CATEGORIES,
            "observation_statuses": OBSERVATION_STATUSES,
            "hypothesis_statuses": HYPOTHESIS_STATUSES,
            "asset_kinds": ASSET_KINDS,
            "asset_environments": ASSET_ENVIRONMENTS,
            "endpoint_protocols": ENDPOINT_PROTOCOLS,
            "fields": FIELDS,
        }
    )


@api_bp.get("/programs")
@api_key_required
def list_programs():
    field = request.args.get("field", "")
    query = Program.query
    if field:
        query = query.filter_by(field=field)
    programs = query.order_by(Program.active.desc(), Program.name).all()
    return jsonify([program.to_dict() for program in programs])


@api_bp.get("/programs/<int:pid>")
@api_key_required
def get_program(pid):
    return jsonify(Program.query.get_or_404(pid).to_dict())


@api_bp.post("/programs")
@api_key_required
def create_program():
    data = request.get_json(force=True) or {}
    err = _require_fields(data, "name")
    if err:
        return err
    from ..workspaces import choose_workspace_slug, ensure_program_workspace
    try:
        workspace_slug = choose_workspace_slug(data["name"], data.get("workspace_slug"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    program = Program(
        name=data["name"].strip(),
        workspace_slug=workspace_slug,
        platform=data.get("platform", "private"),
        program_url=data.get("program_url"),
        logo_url=data.get("logo_url"),
        scope_in=data.get("scope_in", ""),
        scope_out=data.get("scope_out", ""),
        auth_egress=data.get("auth_egress", ""),
        notes=data.get("notes", ""),
        field=data.get("field", "web"),
        summary=data.get("summary", ""),
        auto_brief=data.get("auto_brief", ""),
        tech_stack=data.get("tech_stack", ""),
        active=data.get("active", True),
    )
    _save(program)
    ensure_program_workspace(program)
    return jsonify(program.to_dict()), 201


@api_bp.patch("/programs/<int:pid>")
@api_key_required
def update_program(pid):
    program = Program.query.get_or_404(pid)
    data = request.get_json(force=True) or {}
    if "workspace_slug" in data:
        return jsonify({"error": "workspace_slug is immutable"}), 400
    _apply_fields(program, data, [
        "name", "platform", "program_url", "scope_in", "scope_out", "auth_egress",
        "field", "summary", "auto_brief", "tech_stack", "notes",
    ])
    if "logo_url" in data:
        program.logo_url = data.get("logo_url")
    if "active" in data:
        program.active = bool(data["active"])
    _touch(program)
    _save()
    from ..workspaces import ensure_program_workspace
    ensure_program_workspace(program)
    return jsonify(program.to_dict())


@api_bp.delete("/programs/<int:pid>")
@api_key_required
def delete_program(pid):
    program = Program.query.get_or_404(pid)
    db.session.delete(program)
    _save()
    return jsonify({"deleted": pid})


@api_bp.get("/programs/<int:pid>/context")
@api_key_required
def get_target_context(pid):
    ctx = TargetContext.query.filter_by(program_id=pid).first()
    if not ctx:
        return jsonify({"program_id": pid, "data": {}})
    return jsonify(ctx.to_dict())


@api_bp.put("/programs/<int:pid>/context")
@api_key_required
def save_target_context(pid):
    _require_program(pid)
    data = request.get_json(force=True) or {}
    payload = data.get("data", data)

    ctx = TargetContext.query.filter_by(program_id=pid).first()
    if ctx:
        ctx.data = payload
    else:
        ctx = TargetContext(program_id=pid, _data=json.dumps(payload))
        db.session.add(ctx)
    _save()
    return jsonify(ctx.to_dict()), 201


@api_bp.patch("/programs/<int:pid>/context")
@api_key_required
def patch_target_context(pid):
    """Partial update — merges provided keys into existing context."""
    _require_program(pid)
    data = request.get_json(force=True) or {}
    payload = data.get("data", data)

    ctx = TargetContext.query.filter_by(program_id=pid).first()
    if ctx:
        existing = ctx.data
        existing.update(payload)
        ctx.data = existing
    else:
        ctx = TargetContext(program_id=pid, _data=json.dumps(payload))
        db.session.add(ctx)
    _save()
    return jsonify(ctx.to_dict()), 200


# ── Credential Vault ────────────────────────────────────────────────────────────


@api_bp.get("/programs/<int:pid>/credentials")
@api_key_required
def list_credentials(pid):
    _require_program(pid)
    creds = Credential.query.filter_by(program_id=pid).order_by(Credential.label).all()
    return jsonify([c.to_dict(include_secret=False) for c in creds])


@api_bp.post("/programs/<int:pid>/credentials")
@api_key_required
def create_credential(pid):
    _require_program(pid)
    data = request.get_json(force=True) or {}
    label = (data.get("label") or "").strip()
    if not label:
        return jsonify({"error": "label is required"}), 400
    secret = (data.get("secret_encrypted") or "").strip()
    if not secret:
        return jsonify({"error": "secret_encrypted is required"}), 400

    cred = Credential(
        program_id=pid,
        label=label,
        credential_type=data.get("credential_type", "password"),
        username_encrypted=data.get("username_encrypted"),
        secret_encrypted=secret,
        url=data.get("url"),
        notes=data.get("notes", ""),
        active=data.get("active", True),
    )
    db.session.add(cred)
    _save()
    return jsonify(cred.to_dict(include_secret=True)), 201


@api_bp.delete("/credentials/<int:cid>")
@api_key_required
def delete_credential(cid):
    cred = Credential.query.get_or_404(cid)
    db.session.delete(cred)
    _save()
    return jsonify({"deleted": True})


# ── Auth Sessions (browser-captured, reusable across agents) ──────────────────
#
# Populated by .claude/skills/bb-huge/scripts/bb-import-har.py after someone logs in
# via a real browser (browsermcp) and exports a HAR. Any other agent calls
# GET .../sessions/active to get ready-to-use cookies/headers instead of
# handling login/MFA/CSRF itself. One row per (program_id, label) — saving
# again with the same label upserts in place. See
# .claude/skills/bb-huge/references/bb-multiagent-orchestration.md for the SOP.


@api_bp.get("/programs/<int:pid>/sessions")
@api_key_required
def list_sessions(pid):
    _require_program(pid)
    include_secret = request.args.get("include_secret") == "1"
    sessions = AuthSession.query.filter_by(program_id=pid).order_by(AuthSession.label).all()
    return jsonify([s.to_dict(include_secret=include_secret) for s in sessions])


@api_bp.post("/programs/<int:pid>/sessions")
@api_key_required
def save_session(pid):
    _require_program(pid)
    data = request.get_json(force=True) or {}
    label = (data.get("label") or "default").strip() or "default"

    auth_type = data.get("auth_type", "cookie")
    err = _validate_from_data(auth_type, "auth_type", AUTH_SESSION_TYPES)
    if err:
        return err

    session_row = AuthSession.query.filter_by(program_id=pid, label=label).first()
    if session_row is None:
        session_row = AuthSession(program_id=pid, label=label)
        db.session.add(session_row)

    session_row.base_url = data.get("base_url", session_row.base_url)
    session_row.auth_type = auth_type
    session_row.cookies_encrypted = _json_text(data.get("cookies"))
    session_row.headers_encrypted = _json_text(data.get("headers"))
    session_row.status = "active"
    session_row.captured_by = data.get("captured_by")
    session_row.source = data.get("source", "har_import")
    session_row.notes = data.get("notes", session_row.notes or "")
    session_row.captured_at = datetime.now(timezone.utc)
    session_row.expires_at = _parse_datetime(data.get("expires_at"))
    _touch(session_row)
    _save()
    _refresh_program_secrets(pid)
    return jsonify(session_row.to_dict(include_secret=True)), 201


@api_bp.get("/programs/<int:pid>/sessions/active")
@api_key_required
def get_active_session(pid):
    _require_program(pid)
    label = (request.args.get("label") or "default").strip() or "default"
    session_row = AuthSession.query.filter_by(program_id=pid, label=label).first()
    if session_row is None:
        return jsonify({"error": f"no session captured for label '{label}'"}), 404
    expires_at = session_row.expires_at
    if expires_at and (expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=timezone.utc)) <= datetime.now(timezone.utc):
        session_row.status = "expired"
        _touch(session_row)
        _save()
        return jsonify({
            "error": f"session for label '{label}' expired; refresh it with bb_save_session",
            "session": session_row.to_dict(include_secret=False),
        }), 409
    return jsonify(session_row.to_dict(include_secret=True))


@api_bp.patch("/sessions/<int:sid>")
@api_key_required
def update_session(sid):
    session_row = AuthSession.query.get_or_404(sid)
    data = request.get_json(force=True) or {}

    _apply_fields(session_row, data, ["base_url", "captured_by", "source", "notes"])

    if "status" in data:
        err = _validate_from_data(data, "status", AUTH_SESSION_STATUSES)
        if err:
            return err
        session_row.status = data["status"]

    if "auth_type" in data:
        err = _validate_from_data(data, "auth_type", AUTH_SESSION_TYPES)
        if err:
            return err
        session_row.auth_type = data["auth_type"]

    if "cookies" in data:
        session_row.cookies_encrypted = _json_text(data["cookies"])
    if "headers" in data:
        session_row.headers_encrypted = _json_text(data["headers"])

    _touch(session_row)
    _save()
    _refresh_program_secrets(session_row.program_id)
    return jsonify(session_row.to_dict(include_secret=True))


@api_bp.delete("/sessions/<int:sid>")
@api_key_required
def delete_session(sid):
    session_row = AuthSession.query.get_or_404(sid)
    pid = session_row.program_id
    db.session.delete(session_row)
    _save()
    _refresh_program_secrets(pid)
    return jsonify({"deleted": True})


# ── Identities (self-managed target accounts: email + login + lifecycle) ──────
#
# The layer that lets an agent self-register instead of stopping to ask the
# operator for an account. `provision` mints a disposable inbox (app/mailclient.py);
# self-registering test accounts is always available (core to hunting). The
# agent then drives the target's signup via browser/curl, reads the OTP/magic
# link from GET .../inbox, stores the login secret via PATCH, captures the
# cookie session with bb_save_session (AuthSession, same label), and sets
# status=active. Many identities per program via distinct labels
# (attacker/victim/admin) for IDOR/BOLA/priv-esc testing.


def _identity_from_data(pid, data):
    return Identity(
        program_id=pid,
        label=(data.get("label") or "default").strip() or "default",
        email_address=data.get("email_address"),
        email_provider=data.get("email_provider", "manual"),
        email_password_encrypted=data.get("email_password"),
        login_username_encrypted=data.get("login_username"),
        login_secret_encrypted=data.get("login_secret"),
        login_url=data.get("login_url"),
        phone=data.get("phone"),
        status=data.get("status", "email_ready"),
        created_by=data.get("created_by"),
        notes=data.get("notes", ""),
    )


@api_bp.get("/programs/<int:pid>/identities")
@api_key_required
def list_identities(pid):
    _require_program(pid)
    include_secret = request.args.get("include_secret") == "1"
    rows = Identity.query.filter_by(program_id=pid).order_by(Identity.label).all()
    return jsonify([i.to_dict(include_secret=include_secret) for i in rows])


@api_bp.post("/programs/<int:pid>/identities")
@api_key_required
def create_identity(pid):
    """Record an account you obtained elsewhere (operator-supplied or manually
    registered). Not gated — it stores an existing account rather than creating
    one on the target. Upserts by (program_id, label)."""
    _require_program(pid)
    data = request.get_json(force=True) or {}
    err = _validate_from_data(data, "status", IDENTITY_STATUSES)
    if err:
        return err
    label = (data.get("label") or "default").strip() or "default"
    row = Identity.query.filter_by(program_id=pid, label=label).first()
    if row is None:
        row = _identity_from_data(pid, data)
        db.session.add(row)
    else:
        _apply_identity_fields(row, data)
    _touch(row)
    _save()
    _refresh_program_secrets(pid)
    return jsonify(row.to_dict(include_secret=True)), 201


@api_bp.post("/programs/<int:pid>/identities/provision")
@api_key_required
def provision_identity(pid):
    """Mint a disposable inbox and open a new identity (status=email_ready).
    Always available — self-registering test accounts is core to hunting."""
    _require_program(pid)
    data = request.get_json(force=True) or {}
    provider = data.get("email_provider", mailclient.DEFAULT_PROVIDER)
    label = (data.get("label") or "default").strip() or "default"
    if Identity.query.filter_by(program_id=pid, label=label).first():
        return jsonify({"error": f"identity label '{label}' already exists for this program"}), 409

    try:
        mailbox = mailclient.provision(provider=provider)
    except Exception as exc:  # network/API failure — surface, don't crash
        return jsonify({"error": f"email provisioning failed: {exc}"}), 502

    row = Identity(
        program_id=pid,
        label=label,
        email_address=mailbox["address"],
        email_provider=mailbox["provider"],
        email_password_encrypted=mailbox["password"],
        email_token_encrypted=mailbox.get("token"),
        login_url=data.get("login_url"),
        status="email_ready",
        created_by=data.get("created_by"),
        notes=data.get("notes", ""),
    )
    db.session.add(row)
    _save()
    _refresh_program_secrets(pid)
    return jsonify(row.to_dict(include_secret=True)), 201


@api_bp.get("/identities/<int:iid>")
@api_key_required
def get_identity(iid):
    row = Identity.query.get_or_404(iid)
    return jsonify(row.to_dict(include_secret=True))


@api_bp.get("/identities/<int:iid>/inbox")
@api_key_required
def identity_inbox(iid):
    """Read the disposable inbox to pull an OTP / magic link. `match` filters
    (subject/from/intro substring); `extract=1` also returns codes+links per
    message (reads full bodies). No polling loop — call when you expect mail."""
    row = Identity.query.get_or_404(iid)
    if not row.email_address or row.email_provider not in mailclient.PROVIDERS:
        return jsonify({"error": "identity has no readable disposable inbox (provider is 'manual' or unset)"}), 400
    try:
        result = mailclient.list_messages(
            row.email_provider,
            row.email_address,
            row.email_password_encrypted,
            token=row.email_token_encrypted,
            match=request.args.get("match"),
            extract=request.args.get("extract") == "1",
        )


    except Exception as exc:
        return jsonify({"error": f"inbox read failed: {exc}"}), 502
    return jsonify(result)


def _apply_identity_fields(row, data):
    mapping = {
        "email_address": "email_address",
        "email_provider": "email_provider",
        "email_password": "email_password_encrypted",
        "login_username": "login_username_encrypted",
        "login_secret": "login_secret_encrypted",
        "login_url": "login_url",
        "phone": "phone",
        "status": "status",
        "notes": "notes",
        "label": "label",
    }
    for key, attr in mapping.items():
        if key in data:
            setattr(row, attr, data[key])


@api_bp.patch("/identities/<int:iid>")
@api_key_required
def update_identity(iid):
    row = Identity.query.get_or_404(iid)
    data = request.get_json(force=True) or {}
    err = _validate_from_data(data, "status", IDENTITY_STATUSES)
    if err:
        return err
    _apply_identity_fields(row, data)
    _touch(row)
    _save()
    _refresh_program_secrets(row.program_id)
    return jsonify(row.to_dict(include_secret=True))


@api_bp.delete("/identities/<int:iid>")
@api_key_required
def delete_identity(iid):
    row = Identity.query.get_or_404(iid)
    pid = row.program_id
    db.session.delete(row)
    _save()
    _refresh_program_secrets(pid)
    return jsonify({"deleted": True})


# ── Alert Rules ─────────────────────────────────────────────────────────────────


@api_bp.get("/programs/<int:pid>/alerts")
@api_key_required
def list_alert_rules(pid):
    query = AlertRule.query.filter(
        db.or_(AlertRule.program_id == pid, AlertRule.program_id.is_(None))
    ).order_by(AlertRule.name)
    return jsonify([r.to_dict() for r in query.all()])


@api_bp.post("/programs/<int:pid>/alerts")
@api_key_required
def create_alert_rule(pid):
    _require_program(pid)
    data = request.get_json(force=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "name is required"}), 400
    event = (data.get("trigger_event") or "").strip()
    if not event:
        return jsonify({"error": "trigger_event is required"}), 400

    rule = AlertRule(
        program_id=pid,
        name=name,
        trigger_event=event,
        filter_expression=data.get("filter_expression", ""),
        webhook_url=data.get("webhook_url"),
        discord_channel=data.get("discord_channel"),
        telegram_chat_id=data.get("telegram_chat_id"),
        slack_webhook_url=data.get("slack_webhook_url"),
        active=data.get("active", True),
    )
    db.session.add(rule)
    _save()
    return jsonify(rule.to_dict()), 201


@api_bp.patch("/alerts/<int:rid>")
@api_key_required
def update_alert_rule(rid):
    rule = AlertRule.query.get_or_404(rid)
    data = request.get_json(force=True) or {}
    for field in ("name", "trigger_event", "filter_expression", "webhook_url",
                  "discord_channel", "telegram_chat_id", "slack_webhook_url"):
        if field in data:
            setattr(rule, field, data[field])
    if "active" in data:
        rule.active = bool(data["active"])
    _save()
    return jsonify(rule.to_dict())


@api_bp.delete("/alerts/<int:rid>")
@api_key_required
def delete_alert_rule(rid):
    rule = AlertRule.query.get_or_404(rid)
    db.session.delete(rule)
    _save()
    return jsonify({"deleted": True})


# ── Report Drafts ──────────────────────────────────────────────────────────────


@api_bp.get("/findings/<int:fid>/drafts")
@api_key_required
def list_report_drafts(fid):
    Finding.query.get_or_404(fid)
    drafts = ReportDraft.query.filter_by(finding_id=fid).order_by(ReportDraft.version.desc()).all()
    return jsonify([d.to_dict() for d in drafts])


@api_bp.post("/findings/<int:fid>/drafts")
@api_key_required
def create_report_draft(fid):
    finding = Finding.query.get_or_404(fid)
    data = request.get_json(force=True) or {}

    prev = ReportDraft.query.filter_by(finding_id=fid).order_by(ReportDraft.version.desc()).first()
    next_ver = (prev.version + 1) if prev else 1

    draft = ReportDraft(
        finding_id=fid,
        version=next_ver,
        title=data.get("title", finding.title),
        description=data.get("description", ""),
        poc=data.get("poc", ""),
        summary=data.get("summary", ""),
        impact=data.get("impact", ""),
        cwe=data.get("cwe", finding.cwe),
        cvss=data.get("cvss", finding.cvss),
    )
    db.session.add(draft)
    _save()
    return jsonify(draft.to_dict()), 201


@api_bp.get("/findings/<int:fid>/drafts/<int:vid>")
@api_key_required
def get_report_draft(fid, vid):
    draft = ReportDraft.query.filter_by(finding_id=fid, version=vid).first_or_404()
    return jsonify(draft.to_dict())


# ── Session Resume ──────────────────────────────────────────────────────────────


@api_bp.get("/programs/<int:pid>/diff")
@api_key_required
def get_program_diff(pid):
    _require_program(pid)
    since_raw = request.args.get("since", "")
    if not since_raw:
        return jsonify({"error": "since parameter is required (ISO datetime)"}), 400

    since_dt = _parse_datetime(since_raw)
    if not since_dt:
        return jsonify({"error": "cannot parse since value"}), 400

    new_findings = Finding.query.filter(
        Finding.program_id == pid, Finding.created_at >= since_dt
    ).order_by(Finding.created_at.desc()).all()

    updated_findings = Finding.query.filter(
        Finding.program_id == pid,
        Finding.updated_at >= since_dt,
        Finding.created_at < since_dt,
    ).order_by(Finding.updated_at.desc()).all()

    new_observations = Observation.query.filter(
        Observation.program_id == pid, Observation.created_at >= since_dt
    ).order_by(Observation.created_at.desc()).all()

    new_hypotheses = Hypothesis.query.filter(
        Hypothesis.program_id == pid, Hypothesis.created_at >= since_dt
    ).order_by(Hypothesis.created_at.desc()).all()

    new_recon = ReconEntry.query.filter(
        ReconEntry.program_id == pid, ReconEntry.created_at >= since_dt
    ).order_by(ReconEntry.created_at.desc()).all()

    return jsonify({
        "since": since_raw,
        "new_findings": [f.to_dict() for f in new_findings],
        "updated_findings": [f.to_dict() for f in updated_findings],
        "new_observations": [o.to_dict() for o in new_observations],
        "new_hypotheses": [h.to_dict() for h in new_hypotheses],
        "new_recon": [r.to_dict() for r in new_recon],
    })


# ── Scope History ───────────────────────────────────────────────────────────────


@api_bp.get("/programs/<int:pid>/assets/history")
@api_key_required
def get_scope_history(pid):
    _require_program(pid)
    assets = Asset.query.filter_by(program_id=pid).order_by(Asset.version.desc(), Asset.identifier).all()
    return jsonify({
        "program_id": pid,
        "assets": [a.to_dict() for a in assets],
    })


@api_bp.post("/programs/<int:pid>/assets/version-bump")
@api_key_required
def bump_asset_version(pid):
    """Increment version for all active assets — use when scope changes."""
    _require_program(pid)
    data = request.get_json(force=True) or {}
    deprecate_ids = data.get("deprecate_ids", [])
    new_version = data.get("new_version")

    if deprecate_ids:
        now = datetime.now(timezone.utc)
        for asset in Asset.query.filter(Asset.id.in_(deprecate_ids), Asset.program_id == pid).all():
            asset.active = False
            asset.deprecated_at = now
            _touch(asset)

    if new_version is not None:
        assets = Asset.query.filter_by(program_id=pid).all()
        for asset in assets:
            asset.version = new_version
    else:
        assets = Asset.query.filter_by(program_id=pid, active=True).all()
        for asset in assets:
            asset.version += 1

    _save()
    return jsonify({"ok": True})


@api_bp.get("/programs/<int:pid>/brief")
@api_key_required
def get_program_brief(pid):
    program = Program.query.get_or_404(pid)
    context = TargetContext.query.filter_by(program_id=pid).first()
    recent_findings = (
        Finding.query.filter_by(program_id=pid)
        .order_by(Finding.updated_at.desc())
        .limit(10)
        .all()
    )
    recent_recon = (
        ReconEntry.query.filter_by(program_id=pid)
        .order_by(ReconEntry.created_at.desc())
        .limit(15)
        .all()
    )
    open_observations = (
        Observation.query.filter(
            Observation.program_id == pid,
            Observation.status.in_(["open", "testing"]),
        )
        .order_by(Observation.updated_at.desc())
        .limit(10)
        .all()
    )
    open_hypotheses = (
        Hypothesis.query.filter(
            Hypothesis.program_id == pid,
            Hypothesis.status.in_(["open", "testing", "confirmed"]),
        )
        .order_by(Hypothesis.updated_at.desc())
        .limit(10)
        .all()
    )

    return jsonify(
        {
            "program": program.to_dict(),
            "target_context": context.to_dict() if context else {"program_id": pid, "data": {}},
            "counts": {
                "findings": Finding.query.filter_by(program_id=pid).count(),
                "recon_entries": ReconEntry.query.filter_by(program_id=pid).count(),
                "open_observations": Observation.query.filter(
                    Observation.program_id == pid,
                    Observation.status.in_(["open", "testing"]),
                ).count(),
                "open_hypotheses": Hypothesis.query.filter(
                    Hypothesis.program_id == pid,
                    Hypothesis.status.in_(["open", "testing", "confirmed"]),
                ).count(),
                "artifacts": Artifact.query.filter_by(program_id=pid).count(),
                "identities": Identity.query.filter_by(program_id=pid).count(),
                "by_field": {
                    f: Finding.query.filter_by(program_id=pid, field=f).count()
                    for f in FIELDS
                },
            },
            "recent_findings": [_finding_summary(finding) for finding in recent_findings],
            "recent_recon": [entry.to_dict() for entry in recent_recon],
            "open_observations": [
                _observation_summary(observation) for observation in open_observations
            ],
            "open_hypotheses": [
                _hypothesis_summary(hypothesis) for hypothesis in open_hypotheses
            ],
            "duplicate_hotspots": _top_duplicate_hotspots(pid),
            "identities": [
                i.to_dict()
                for i in Identity.query.filter_by(program_id=pid).order_by(Identity.label).all()
            ],
        }
    )


@api_bp.get("/programs/<int:pid>/recon")
@api_key_required
def list_recon(pid):
    category = request.args.get("category", "")
    q = request.args.get("q", "").strip()
    query = ReconEntry.query.filter_by(program_id=pid)
    if category:
        query = query.filter_by(category=category)
    if q:
        query = query.filter(ReconEntry.value.contains(q))
    offset = request.args.get("offset", 0, type=int)
    entries = (
        query.order_by(ReconEntry.category, ReconEntry.created_at.desc())
        .offset(offset)
        .limit(_limit_arg())
        .all()
    )
    return jsonify([entry.to_dict() for entry in entries])


@api_bp.post("/programs/<int:pid>/recon")
@api_key_required
def add_recon(pid):
    _require_program(pid)
    data = request.get_json(force=True) or {}
    err = _require_fields(data, "value")
    if err:
        return err
    recon_entry = ReconEntry(
        program_id=pid,
        category=data.get("category", "subdomain"),
        value=data["value"].strip(),
        notes=data.get("notes", ""),
        source=data.get("source", ""),
    )
    _save(recon_entry)
    return jsonify(recon_entry.to_dict()), 201


def _import_recon_entries(program_id, entries_data):
    """Shared by the /recon/batch route and the background recon runner
    (app/recon_runner.py) — same dedup/creation logic either way."""
    existing = {
        (category, value)
        for category, value in db.session.query(ReconEntry.category, ReconEntry.value).filter_by(program_id=program_id)
    }

    created = []
    errors = []
    skipped = 0
    for idx, entry_data in enumerate(entries_data):
        value = (entry_data.get("value") or "").strip()
        if not value:
            errors.append({"index": idx, "error": "value is required"})
            continue

        category = entry_data.get("category", "subdomain")
        if category not in RECON_CATEGORIES:
            errors.append({"index": idx, "error": f"category must be one of {RECON_CATEGORIES}"})
            continue

        if (category, value) in existing:
            skipped += 1
            continue
        existing.add((category, value))

        recon_entry = ReconEntry(
            program_id=program_id,
            category=category,
            value=value,
            notes=entry_data.get("notes", ""),
            source=entry_data.get("source", ""),
        )
        db.session.add(recon_entry)
        created.append(recon_entry)

    if created:
        _save()

    return created, errors, skipped


@api_bp.post("/programs/<int:pid>/recon/batch")
@api_key_required
def create_recon_batch(pid):
    """Bulk-import recon entries (subdomains, params, tech, etc.) from
    external tool output. Skips entries that duplicate an existing
    (program_id, category, value) row instead of erroring, since imports
    get re-run on overlapping tool output."""
    _require_program(pid)
    data = request.get_json(force=True) or {}
    entries_data = data.get("entries", [])
    if not entries_data or not isinstance(entries_data, list):
        return jsonify({"error": "entries list is required"}), 400

    created, errors, skipped = _import_recon_entries(pid, entries_data)

    return jsonify({
        "created": [entry.to_dict() for entry in created],
        "errors": errors,
        "total_created": len(created),
        "total_skipped_duplicates": skipped,
        "total_errors": len(errors),
    }), 201 if created else 400


@api_bp.get("/programs/<int:pid>/recon/summary")
@api_key_required
def get_recon_summary(pid):
    """Counts only, no rows — the shape of the haystack before drilling
    into a bounded search."""
    _require_program(pid)

    recon_by_category = dict(
        db.session.query(ReconEntry.category, db.func.count(ReconEntry.id))
        .filter_by(program_id=pid)
        .group_by(ReconEntry.category)
        .all()
    )
    assets_by_kind = dict(
        db.session.query(Asset.kind, db.func.count(Asset.id))
        .filter_by(program_id=pid)
        .group_by(Asset.kind)
        .all()
    )
    endpoints_by_method = dict(
        db.session.query(Endpoint.method, db.func.count(Endpoint.id))
        .join(Asset, Endpoint.asset_id == Asset.id)
        .filter(Asset.program_id == pid)
        .group_by(Endpoint.method)
        .all()
    )

    return jsonify({
        "program_id": pid,
        "recon_by_category": recon_by_category,
        "recon_total": sum(recon_by_category.values()),
        "assets_by_kind": assets_by_kind,
        "assets_total": sum(assets_by_kind.values()),
        "endpoints_by_method": endpoints_by_method,
        "endpoints_total": sum(endpoints_by_method.values()),
    })


@api_bp.delete("/recon/<int:rid>")
@api_key_required
def delete_recon(rid):
    recon_entry = ReconEntry.query.get_or_404(rid)
    db.session.delete(recon_entry)
    _save()
    return jsonify({"deleted": rid})


@api_bp.get("/programs/<int:pid>/observations")
@api_key_required
def list_observations(pid):
    _require_program(pid)
    status = request.args.get("status", "").strip()
    if status and status not in COVERAGE_STATUSES:
        return jsonify({"error": f"status must be one of {COVERAGE_STATUSES}"}), 400
    category = request.args.get("category", "").strip()
    query = Observation.query.filter_by(program_id=pid)
    if status:
        query = query.filter_by(status=status)
    if category:
        query = query.filter_by(category=category)
    observations = query.order_by(Observation.updated_at.desc()).limit(_limit_arg()).all()
    return jsonify([observation.to_dict() for observation in observations])


@api_bp.post("/programs/<int:pid>/observations")
@api_key_required
def create_observation(pid):
    _require_program(pid)
    data = request.get_json(force=True) or {}
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify({"error": "title is required"}), 400

    category = data.get("category", "other")
    err = _validate_from_data(category, "category", OBSERVATION_CATEGORIES)
    if err:
        return err

    status = data.get("status", "open")
    err = _validate_from_data(status, "status", OBSERVATION_STATUSES)
    if err:
        return err

    confidence = data.get("confidence", "medium")
    err = _validate_from_data(confidence, "confidence", CONFIDENCE_LEVELS)
    if err:
        return err

    priority = data.get("priority", "warm")
    err = _validate_from_data(priority, "priority", OBSERVATION_PRIORITIES)
    if err:
        return err

    observation = Observation(
        program_id=pid,
        title=title,
        summary=data.get("summary", ""),
        category=category,
        status=status,
        agent=data.get("agent", "manual"),
        source_tool=data.get("source_tool"),
        confidence=confidence,
        priority=priority,
        rationale=data.get("rationale", ""),
    )
    _save(observation)
    return jsonify(observation.to_dict()), 201


@api_bp.get("/observations/<int:oid>")
@api_key_required
def get_observation(oid):
    return jsonify(Observation.query.get_or_404(oid).to_dict())


@api_bp.patch("/observations/<int:oid>")
@api_key_required
def update_observation(oid):
    observation = Observation.query.get_or_404(oid)
    data = request.get_json(force=True) or {}

    _apply_fields(observation, data, ["title", "summary", "agent", "source_tool", "rationale"])

    for field, allowed in [
        ("category", OBSERVATION_CATEGORIES),
        ("status", OBSERVATION_STATUSES),
        ("confidence", CONFIDENCE_LEVELS),
        ("priority", OBSERVATION_PRIORITIES),
    ]:
        if field in data:
            err = _validate_from_data(data, field, allowed)
            if err:
                return err
            setattr(observation, field, data[field])

    # Dead-end guard: closing an observation must record WHY, so the autonomous
    # loop has a durable reason and won't silently re-test a ruled-out surface.
    if observation.status == "closed" and not (observation.rationale or "").strip():
        return jsonify(
            {"error": "closing an observation requires a rationale (why it's a dead end)"}
        ), 400

    _touch(observation)
    _save()
    return jsonify(observation.to_dict())


@api_bp.delete("/observations/<int:oid>")
@api_key_required
def delete_observation(oid):
    observation = Observation.query.get_or_404(oid)
    db.session.delete(observation)
    _save()
    return jsonify({"deleted": oid})


@api_bp.post("/observations/<int:oid>/promote")
@api_key_required
def promote_observation(oid):
    observation = Observation.query.get_or_404(oid)
    data = request.get_json(force=True) or {}

    title = (data.get("title") or observation.title).strip()
    if not title:
        return jsonify({"error": "title is required"}), 400

    severity_hint = data.get("severity_hint")
    if severity_hint:
        err = _validate_from_data(severity_hint, "severity_hint", SEVERITIES)
        if err:
            return err

    status = data.get("status", "open")
    err = _validate_from_data(status, "status", HYPOTHESIS_STATUSES)
    if err:
        return err

    confidence = data.get("confidence", observation.confidence)
    err = _validate_from_data(confidence, "confidence", CONFIDENCE_LEVELS)
    if err:
        return err

    hypothesis = Hypothesis(
        program_id=observation.program_id,
        observation_id=observation.id,
        title=title,
        weakness_hint=data.get("weakness_hint"),
        cwe=data.get("cwe"),
        severity_hint=severity_hint,
        attack_path=data.get("attack_path", observation.summary),
        impact_hypothesis=data.get("impact_hypothesis", ""),
        status=status,
        agent=data.get("agent", observation.agent),
        confidence=confidence,
    )
    observation.status = "promoted"
    _touch(observation)

    _save(hypothesis)
    return jsonify({"observation": observation.to_dict(), "hypothesis": hypothesis.to_dict()}), 201


@api_bp.get("/programs/<int:pid>/hypotheses")
@api_key_required
def list_hypotheses(pid):
    _require_program(pid)
    status = request.args.get("status", "").strip()
    query = Hypothesis.query.filter_by(program_id=pid)
    if status:
        query = query.filter_by(status=status)
    hypotheses = query.order_by(Hypothesis.updated_at.desc()).limit(_limit_arg()).all()
    return jsonify([hypothesis.to_dict() for hypothesis in hypotheses])


@api_bp.post("/programs/<int:pid>/hypotheses")
@api_key_required
def create_hypothesis(pid):
    _require_program(pid)
    data = request.get_json(force=True) or {}
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify({"error": "title is required"}), 400

    status = data.get("status", "open")
    err = _validate_from_data(status, "status", HYPOTHESIS_STATUSES)
    if err:
        return err

    confidence = data.get("confidence", "medium")
    err = _validate_from_data(confidence, "confidence", CONFIDENCE_LEVELS)
    if err:
        return err

    severity_hint = data.get("severity_hint")
    if severity_hint:
        err = _validate_from_data(severity_hint, "severity_hint", SEVERITIES)
        if err:
            return err

    observation_id = data.get("observation_id")
    if observation_id:
        observation = Observation.query.get_or_404(observation_id)
        err = _check_ownership(observation, pid, "observation_id")
        if err:
            return err

    hypothesis = Hypothesis(
        program_id=pid,
        observation_id=observation_id or None,
        title=title,
        weakness_hint=data.get("weakness_hint"),
        cwe=data.get("cwe"),
        severity_hint=severity_hint,
        attack_path=data.get("attack_path", ""),
        impact_hypothesis=data.get("impact_hypothesis", ""),
        status=status,
        agent=data.get("agent", "manual"),
        confidence=confidence,
    )
    _save(hypothesis)
    return jsonify(hypothesis.to_dict()), 201


@api_bp.get("/hypotheses/<int:hid>")
@api_key_required
def get_hypothesis(hid):
    return jsonify(Hypothesis.query.get_or_404(hid).to_dict())


@api_bp.patch("/hypotheses/<int:hid>")
@api_key_required
def update_hypothesis(hid):
    hypothesis = Hypothesis.query.get_or_404(hid)
    data = request.get_json(force=True) or {}

    _apply_fields(hypothesis, data, [
        "title", "weakness_hint", "cwe", "attack_path", "impact_hypothesis", "agent",
    ])

    if "severity_hint" in data:
        severity_hint = data["severity_hint"]
        if severity_hint:
            err = _validate_from_data(severity_hint, "severity_hint", SEVERITIES)
            if err:
                return err
        hypothesis.severity_hint = severity_hint

    for field, allowed in [
        ("status", HYPOTHESIS_STATUSES),
        ("confidence", CONFIDENCE_LEVELS),
    ]:
        if field in data:
            err = _validate_from_data(data, field, allowed)
            if err:
                return err
            setattr(hypothesis, field, data[field])

    if "observation_id" in data:
        observation_id = data["observation_id"]
        if observation_id:
            observation = Observation.query.get_or_404(observation_id)
            err = _check_ownership(observation, hypothesis.program_id, "observation_id")
            if err:
                return err
        hypothesis.observation_id = observation_id or None

    _touch(hypothesis)
    _save()
    return jsonify(hypothesis.to_dict())


@api_bp.delete("/hypotheses/<int:hid>")
@api_key_required
def delete_hypothesis(hid):
    hypothesis = Hypothesis.query.get_or_404(hid)
    db.session.delete(hypothesis)
    _save()
    return jsonify({"deleted": hid})


@api_bp.post("/hypotheses/<int:hid>/promote")
@api_key_required
def promote_hypothesis(hid):
    hypothesis = Hypothesis.query.get_or_404(hid)
    data = request.get_json(force=True) or {}

    title = (data.get("title") or hypothesis.title).strip()
    if not title:
        return jsonify({"error": "title is required"}), 400

    severity = data.get("severity") or hypothesis.severity_hint or "medium"
    err = _validate_from_data(severity, "severity", SEVERITIES)
    if err:
        return err

    status = data.get("status", "discovered")
    err = _validate_from_data(status, "status", STATUSES)
    if err:
        return err

    confidence = data.get("confidence", "high")
    err = _validate_from_data(confidence, "confidence", CONFIDENCE_LEVELS)
    if err:
        return err

    finding = Finding(
        program_id=hypothesis.program_id,
        hypothesis_id=hypothesis.id,
        title=title,
        target=(data.get("target") or _derive_target_from_hypothesis(hypothesis)).strip(),
        platform=data.get("platform", hypothesis.program.platform),
        field=data.get("field", "web"),
        severity=severity,
        status=status,
        agent=data.get("agent", hypothesis.agent),
        cwe=data.get("cwe") or hypothesis.cwe,
        cvss=_parse_float(data.get("cvss")),
        confidence=confidence,
        description=data.get("description", ""),
        poc=data.get("poc", ""),
    )
    hypothesis.status = "promoted"
    _touch(hypothesis)

    _save(finding)
    return jsonify({"hypothesis": hypothesis.to_dict(), "finding": finding.to_dict()}), 201


# ── Work queue (multi-agent orchestration) ────────────────────────────────────
#
# Generic claim mechanism over the three pipeline stages so a coordinator
# session can dispatch specialist subagents (recon/validate/report) without
# two dispatches grabbing the same item. See
# .claude/skills/bb-huge/references/bb-multiagent-orchestration.md for the SOP.

_WORK_QUEUE_MODELS = {
    "triage": Observation,
    "validate": Hypothesis,
    "report": Finding,
}


def _work_queue_ready(kind, query):
    if kind == "triage":
        return query.filter_by(status="open")
    if kind == "validate":
        return query.filter(Hypothesis.status.in_(["open", "testing"]))
    if kind == "report":
        return query.filter_by(status="confirmed")
    return query


@api_bp.get("/work-queue/next")
@api_key_required
def work_queue_next():
    kind = request.args.get("kind", "").strip()
    if kind not in _WORK_QUEUE_MODELS:
        return jsonify({"error": f"kind must be one of {list(_WORK_QUEUE_MODELS)}"}), 400

    model = _WORK_QUEUE_MODELS[kind]
    query = _work_queue_ready(kind, model.query.filter(model.claimed_by.is_(None)))

    program_id = request.args.get("program_id", type=int)
    if program_id:
        query = query.filter_by(program_id=program_id)

    # Triage dequeues by priority (hot > warm > cold), then oldest-first within a
    # tier — so the autonomous loop tests the most promising surface first.
    order_cols = []
    if kind == "triage":
        order_cols.append(
            db.case(
                (model.priority == "hot", 0),
                (model.priority == "warm", 1),
                (model.priority == "cold", 2),
                else_=3,
            )
        )
    order_cols.append(model.updated_at.asc())
    item = query.order_by(*order_cols).first()
    return jsonify({"kind": kind, "item": item.to_dict() if item else None})


@api_bp.post("/work-queue/claim")
@api_key_required
def work_queue_claim():
    data = request.get_json(force=True) or {}
    kind = data.get("kind", "")
    if kind not in _WORK_QUEUE_MODELS:
        return jsonify({"error": f"kind must be one of {list(_WORK_QUEUE_MODELS)}"}), 400
    err = _require_fields(data, "id", "claimed_by")
    if err:
        return err

    model = _WORK_QUEUE_MODELS[kind]
    updated = (
        db.session.query(model)
        .filter(model.id == data["id"], model.claimed_by.is_(None))
        .update({"claimed_by": data["claimed_by"], "claimed_at": datetime.now(timezone.utc)})
    )
    db.session.commit()

    if not updated:
        item = model.query.get_or_404(data["id"])
        return jsonify({"error": "already claimed", "claimed_by": item.claimed_by}), 409

    item = model.query.get(data["id"])
    return jsonify({"kind": kind, "item": item.to_dict()})


@api_bp.post("/work-queue/release")
@api_key_required
def work_queue_release():
    data = request.get_json(force=True) or {}
    kind = data.get("kind", "")
    if kind not in _WORK_QUEUE_MODELS:
        return jsonify({"error": f"kind must be one of {list(_WORK_QUEUE_MODELS)}"}), 400
    err = _require_fields(data, "id")
    if err:
        return err

    model = _WORK_QUEUE_MODELS[kind]
    item = model.query.get_or_404(data["id"])
    item.claimed_by = None
    item.claimed_at = None
    _save()
    return jsonify({"kind": kind, "item": item.to_dict()})


@api_bp.get("/programs/<int:pid>/artifacts")
@api_key_required
def list_artifacts(pid):
    Program.query.get_or_404(pid)
    query = Artifact.query.filter_by(program_id=pid)

    finding_id = request.args.get("finding_id", type=int)
    hypothesis_id = request.args.get("hypothesis_id", type=int)
    observation_id = request.args.get("observation_id", type=int)

    if finding_id:
        query = query.filter_by(finding_id=finding_id)
    if hypothesis_id:
        query = query.filter_by(hypothesis_id=hypothesis_id)
    if observation_id:
        query = query.filter_by(observation_id=observation_id)
    artifacts = query.order_by(Artifact.uploaded_at.desc()).limit(_limit_arg()).all()
    return jsonify([artifact.to_dict() for artifact in artifacts])


@api_bp.get("/artifacts/<int:artifact_id>")
@api_key_required
def get_artifact(artifact_id):
    return jsonify(Artifact.query.get_or_404(artifact_id).to_dict())


@api_bp.get("/artifacts/<int:artifact_id>/content")
@api_key_required
def get_artifact_content(artifact_id):
    artifact = Artifact.query.get_or_404(artifact_id)
    return send_file(
        artifact.path,
        mimetype=artifact.media_type,
        as_attachment=True,
        download_name=artifact.original_name,
    )


@api_bp.delete("/artifacts/<int:artifact_id>")
@api_key_required
def delete_artifact(artifact_id):
    artifact = Artifact.query.get_or_404(artifact_id)
    try:
        os.remove(artifact.path)
    except OSError:
        pass
    db.session.delete(artifact)
    _save()
    return jsonify({"deleted": artifact_id})


# ── Assets ─────────────────────────────────────────────────────────────────


@api_bp.get("/programs/<int:pid>/assets")
@api_key_required
def list_assets(pid):
    _require_program(pid)
    kind = request.args.get("kind", "").strip()
    q = request.args.get("q", "").strip()
    query = Asset.query.filter_by(program_id=pid)
    if kind:
        query = query.filter_by(kind=kind)
    if q:
        query = query.filter(Asset.identifier.contains(q))
    offset = request.args.get("offset", 0, type=int)
    assets = (
        query.order_by(Asset.kind, Asset.identifier)
        .offset(offset)
        .limit(_limit_arg())
        .all()
    )
    return jsonify([asset.to_dict() for asset in assets])


@api_bp.post("/programs/<int:pid>/assets")
@api_key_required
def create_asset(pid):
    _require_program(pid)
    data = request.get_json(force=True) or {}
    identifier = (data.get("identifier") or "").strip()
    if not identifier:
        return jsonify({"error": "identifier is required"}), 400

    kind = data.get("kind", "other")
    err = _validate_from_data(kind, "kind", ASSET_KINDS)
    if err:
        return err

    environment = data.get("environment", "unknown")
    err = _validate_from_data(environment, "environment", ASSET_ENVIRONMENTS)
    if err:
        return err

    asset = Asset(
        program_id=pid,
        kind=kind,
        identifier=identifier,
        environment=environment,
        notes=data.get("notes", ""),
        active=data.get("active", True),
    )
    _save(asset)
    return jsonify(asset.to_dict()), 201


@api_bp.post("/programs/<int:pid>/assets/batch")
@api_key_required
def create_assets_batch(pid):
    """Batch-create multiple assets under a program."""
    _require_program(pid)
    data = request.get_json(force=True) or {}
    assets_data = data.get("assets", [])
    if not assets_data or not isinstance(assets_data, list):
        return jsonify({"error": "assets list is required"}), 400

    created = []
    errors = []
    for idx, asset_data in enumerate(assets_data):
        identifier = (asset_data.get("identifier") or "").strip()
        if not identifier:
            errors.append({"index": idx, "error": "identifier is required"})
            continue

        kind = asset_data.get("kind", "other")
        if kind not in ASSET_KINDS:
            errors.append({"index": idx, "error": f"kind must be one of {ASSET_KINDS}"})
            continue

        environment = asset_data.get("environment", "unknown")
        if environment not in ASSET_ENVIRONMENTS:
            errors.append({"index": idx, "error": f"environment must be one of {ASSET_ENVIRONMENTS}"})
            continue

        asset = Asset(
            program_id=pid,
            kind=kind,
            identifier=identifier,
            environment=environment,
            notes=asset_data.get("notes", ""),
            active=asset_data.get("active", True),
        )
        db.session.add(asset)
        created.append(asset)

    if created:
        _save()

    return jsonify({
        "created": [asset.to_dict() for asset in created],
        "errors": errors,
        "total_created": len(created),
        "total_errors": len(errors),
    }), 201 if created else 400


@api_bp.patch("/assets/<int:aid>")
@api_key_required
def update_asset(aid):
    asset = Asset.query.get_or_404(aid)
    data = request.get_json(force=True) or {}
    _apply_fields(asset, data, ["identifier", "notes"])

    for field, allowed in [
        ("kind", ASSET_KINDS),
        ("environment", ASSET_ENVIRONMENTS),
    ]:
        if field in data:
            err = _validate_from_data(data, field, allowed)
            if err:
                return err
            setattr(asset, field, data[field])

    if "active" in data:
        asset.active = bool(data["active"])
    _touch(asset)
    _save()
    return jsonify(asset.to_dict())


@api_bp.delete("/assets/<int:aid>")
@api_key_required
def delete_asset(aid):
    asset = Asset.query.get_or_404(aid)
    db.session.delete(asset)
    _save()
    return jsonify({"deleted": aid})


# ── Endpoints ──────────────────────────────────────────────────────────────


@api_bp.get("/assets/<int:aid>/endpoints")
@api_key_required
def list_endpoints(aid):
    Asset.query.get_or_404(aid)
    method = request.args.get("method", "").strip()
    q = request.args.get("q", "").strip()
    query = Endpoint.query.filter_by(asset_id=aid)
    if method:
        query = query.filter_by(method=method)
    if q:
        query = query.filter(Endpoint.path.contains(q))
    offset = request.args.get("offset", 0, type=int)
    endpoints = (
        query.order_by(Endpoint.method, Endpoint.path)
        .offset(offset)
        .limit(_limit_arg())
        .all()
    )
    return jsonify([endpoint.to_dict() for endpoint in endpoints])


@api_bp.get("/programs/<int:pid>/endpoints/search")
@api_key_required
def search_endpoints(pid):
    """Cross-asset endpoint search — for when you don't already know which
    asset to look under. Bounded by limit/offset; never returns the whole
    table (see bb-recon.md)."""
    _require_program(pid)
    q = request.args.get("q", "").strip()
    method = request.args.get("method", "").strip()

    query = Endpoint.query.join(Asset, Endpoint.asset_id == Asset.id).filter(Asset.program_id == pid)
    if method:
        query = query.filter(Endpoint.method == method)
    if q:
        query = query.filter(Endpoint.path.contains(q))

    offset = request.args.get("offset", 0, type=int)
    endpoints = (
        query.order_by(Endpoint.method, Endpoint.path)
        .offset(offset)
        .limit(_limit_arg())
        .all()
    )
    return jsonify([endpoint.to_dict() for endpoint in endpoints])


def _import_endpoints(program_id, endpoints_data, default_asset_kind="subdomain"):
    """Shared by the /endpoints/batch route and the background recon runner
    (app/recon_runner.py) — same auto-asset-creation/dedup logic either way.
    Returns (created, errors, skipped, kind_error). kind_error is set if
    default_asset_kind itself is invalid (checked once, not per-row)."""
    if default_asset_kind not in ASSET_KINDS:
        return [], [], 0, f"default_asset_kind must be one of {ASSET_KINDS}"

    assets_by_identifier = {
        asset.identifier: asset for asset in Asset.query.filter_by(program_id=program_id).all()
    }
    existing_endpoints = {
        (asset_id, method, path)
        for asset_id, method, path in db.session.query(Endpoint.asset_id, Endpoint.method, Endpoint.path)
        .join(Asset, Endpoint.asset_id == Asset.id)
        .filter(Asset.program_id == program_id)
    }

    created = []
    errors = []
    skipped = 0
    for idx, entry_data in enumerate(endpoints_data):
        identifier = (entry_data.get("identifier") or "").strip()
        path = (entry_data.get("path") or "").strip()
        if not identifier or not path:
            errors.append({"index": idx, "error": "identifier and path are required"})
            continue

        method = entry_data.get("method", "GET")
        protocol = entry_data.get("protocol", "https")
        if protocol not in ENDPOINT_PROTOCOLS:
            errors.append({"index": idx, "error": f"protocol must be one of {ENDPOINT_PROTOCOLS}"})
            continue

        asset = assets_by_identifier.get(identifier)
        if asset is None:
            asset = Asset(
                program_id=program_id,
                kind=default_asset_kind,
                identifier=identifier,
                environment="unknown",
            )
            db.session.add(asset)
            db.session.flush()  # assign asset.id without a full commit
            assets_by_identifier[identifier] = asset

        key = (asset.id, method, path)
        if key in existing_endpoints:
            skipped += 1
            continue
        existing_endpoints.add(key)

        endpoint = Endpoint(
            asset_id=asset.id,
            method=method,
            path=path,
            protocol=protocol,
            content_type=entry_data.get("content_type"),
            auth_required=entry_data.get("auth_required"),
            discovered_by=entry_data.get("discovered_by"),
            notes=entry_data.get("notes", ""),
        )
        db.session.add(endpoint)
        created.append(endpoint)

    # Always commit, even if every endpoint was a duplicate — an auto-created
    # Asset for a previously-untracked host must still persist.
    db.session.commit()

    return created, errors, skipped, None


@api_bp.post("/programs/<int:pid>/endpoints/batch")
@api_key_required
def create_endpoints_batch(pid):
    """Bulk-import endpoints from external tool output (katana/gau/
    waybackurls-style URL lists). Auto-resolves/creates the parent Asset by
    `identifier` (hostname) if it doesn't exist yet — the import script
    hands over raw host+path, not pre-resolved asset ids. Skips entries
    that duplicate an existing (asset_id, method, path) row."""
    _require_program(pid)
    data = request.get_json(force=True) or {}
    endpoints_data = data.get("endpoints", [])
    if not endpoints_data or not isinstance(endpoints_data, list):
        return jsonify({"error": "endpoints list is required"}), 400

    default_asset_kind = data.get("default_asset_kind", "subdomain")
    created, errors, skipped, kind_error = _import_endpoints(pid, endpoints_data, default_asset_kind)
    if kind_error:
        return jsonify({"error": kind_error}), 400

    return jsonify({
        "created": [endpoint.to_dict() for endpoint in created],
        "errors": errors,
        "total_created": len(created),
        "total_skipped_duplicates": skipped,
        "total_errors": len(errors),
    }), 201 if created else 400


@api_bp.post("/assets/<int:aid>/endpoints")
@api_key_required
def create_endpoint(aid):
    Asset.query.get_or_404(aid)
    data = request.get_json(force=True) or {}
    path = (data.get("path") or "").strip()
    if not path:
        return jsonify({"error": "path is required"}), 400
    method = data.get("method", "GET")
    protocol = data.get("protocol", "https")
    err = _validate_from_data(protocol, "protocol", ENDPOINT_PROTOCOLS)
    if err:
        return err
    endpoint = Endpoint(
        asset_id=aid,
        method=method,
        path=path,
        protocol=protocol,
        content_type=data.get("content_type"),
        auth_required=data.get("auth_required"),
        discovered_by=data.get("discovered_by"),
        notes=data.get("notes", ""),
    )
    _save(endpoint)
    return jsonify(endpoint.to_dict()), 201


@api_bp.patch("/endpoints/<int:eid>")
@api_key_required
def update_endpoint(eid):
    endpoint = Endpoint.query.get_or_404(eid)
    data = request.get_json(force=True) or {}
    _apply_fields(endpoint, data, ["path", "content_type", "discovered_by", "notes"])
    if "method" in data:
        endpoint.method = data["method"]
    if "protocol" in data:
        err = _validate_from_data(data, "protocol", ENDPOINT_PROTOCOLS)
        if err:
            return err
        endpoint.protocol = data["protocol"]
    if "auth_required" in data:
        endpoint.auth_required = bool(data["auth_required"]) if data["auth_required"] is not None else None
    _touch(endpoint)
    _save()
    return jsonify(endpoint.to_dict())


@api_bp.delete("/endpoints/<int:eid>")
@api_key_required
def delete_endpoint(eid):
    endpoint = Endpoint.query.get_or_404(eid)
    db.session.delete(endpoint)
    _save()
    return jsonify({"deleted": eid})


@api_bp.get("/programs/<int:pid>/coverage")
@api_key_required
def list_coverage(pid):
    _require_program(pid)
    active_endpoints = (
        Endpoint.query.join(Asset)
        .filter(Asset.program_id == pid, Asset.active.is_(True))
        .order_by(Asset.identifier, Endpoint.path, Endpoint.method).all()
    )
    endpoint_ids = [endpoint.id for endpoint in active_endpoints]
    checks = CoverageCheck.query.filter(CoverageCheck.endpoint_id.in_(endpoint_ids)) if endpoint_ids else None
    status = request.args.get("status", "").strip()
    if checks is not None and status:
        checks = checks.filter_by(status=status)
    rows = checks.order_by(CoverageCheck.endpoint_id, CoverageCheck.vulnerability_class).all() if checks is not None else []

    all_required = CoverageCheck.query.filter(
        CoverageCheck.endpoint_id.in_(endpoint_ids), CoverageCheck.required.is_(True)
    ).all() if endpoint_ids else []
    planned_endpoints = {row.endpoint_id for row in all_required}
    incomplete = [row for row in all_required if row.status in {"planned", "testing", "blocked"}]
    complete_statuses = {"passed", "failed", "not_applicable"}
    exhausted = bool(endpoint_ids) and planned_endpoints == set(endpoint_ids) and all(
        row.status in complete_statuses for row in all_required
    )
    by_status = {name: 0 for name in COVERAGE_STATUSES}
    for row in all_required:
        by_status[row.status] += 1
    return jsonify({
        "checks": [row.to_dict() for row in rows],
        "summary": {
            "active_endpoints": len(endpoint_ids),
            "planned_endpoints": len(planned_endpoints),
            "required_checks": len(all_required),
            "incomplete_checks": len(incomplete),
            "unplanned_endpoint_ids": sorted(set(endpoint_ids) - planned_endpoints),
            "by_status": by_status,
            "exhausted": exhausted,
            "exhaustion_rule": "every active endpoint has a required check and every required check is passed, failed, or not_applicable",
        },
    })


@api_bp.post("/endpoints/<int:eid>/coverage")
@api_key_required
def create_coverage(eid):
    endpoint = Endpoint.query.get_or_404(eid)
    data = request.get_json(force=True) or {}
    vulnerability_class = (data.get("vulnerability_class") or "").strip().lower()
    if not vulnerability_class:
        return jsonify({"error": "vulnerability_class is required"}), 400
    status = data.get("status", "planned")
    err = _validate_from_data(status, "status", COVERAGE_STATUSES)
    if err:
        return err
    identity_label = (data.get("identity_label") or "unauthenticated").strip().lower()
    request_variant = (data.get("request_variant") or "default").strip().lower()
    if not identity_label or not request_variant:
        return jsonify({"error": "identity_label and request_variant cannot be blank"}), 400
    asset_version = endpoint.asset.version
    existing = CoverageCheck.query.filter_by(
        endpoint_id=eid, vulnerability_class=vulnerability_class,
        identity_label=identity_label, request_variant=request_variant,
        asset_version=asset_version,
    ).first()
    if existing:
        existing.duplicate_attempts += 1
        _save()
        return jsonify({
            "error": "equivalent coverage check already exists; update it or change identity, variant, or asset version",
            "existing": existing.to_dict(),
        }), 409
    row = CoverageCheck(
        endpoint_id=eid, vulnerability_class=vulnerability_class,
        identity_label=identity_label, request_variant=request_variant,
        asset_version=asset_version, required=data.get("required", True) is not False,
        status=status, evidence=data.get("evidence", ""), rationale=data.get("rationale", ""),
        agent=data.get("agent", "manual"),
    )
    if status in {"passed", "failed", "blocked", "not_applicable"} and not (
        row.evidence.strip() or row.rationale.strip()
    ):
        return jsonify({"error": f"{status} coverage requires evidence or rationale"}), 400
    _save(row)
    return jsonify(row.to_dict()), 201


@api_bp.patch("/coverage/<int:cid>")
@api_key_required
def update_coverage(cid):
    row = CoverageCheck.query.get_or_404(cid)
    data = request.get_json(force=True) or {}
    _apply_fields(row, data, ["evidence", "rationale", "agent"])
    if "required" in data:
        row.required = data["required"] is not False
    if "status" in data:
        err = _validate_from_data(data, "status", COVERAGE_STATUSES)
        if err:
            return err
        row.status = data["status"]
    if row.status in {"passed", "failed", "blocked", "not_applicable"} and not (
        row.evidence.strip() or row.rationale.strip()
    ):
        return jsonify({"error": f"{row.status} coverage requires evidence or rationale"}), 400
    _touch(row)
    _save()
    return jsonify(row.to_dict())


@api_bp.post("/similarity/check")
@api_key_required
def similarity_check():
    data = request.get_json(force=True) or {}

    query = {
        "program_id": data.get("program_id"),
        "target": data.get("target") or data.get("asset_identifier"),
        "title": data.get("title"),
        "cwe": data.get("cwe"),
        "field": data.get("field", ""),
        "description": data.get("description"),
        "endpoint_id": data.get("endpoint_id"),
        "vulnerability_class": data.get("vulnerability_class"),
        "identity_label": data.get("identity_label", "unauthenticated"),
        "request_variant": data.get("request_variant", "default"),
    }

    if query["endpoint_id"] and query["vulnerability_class"]:
        endpoint = Endpoint.query.get_or_404(query["endpoint_id"])
        exact = CoverageCheck.query.filter_by(
            endpoint_id=endpoint.id,
            vulnerability_class=query["vulnerability_class"].strip().lower(),
            identity_label=query["identity_label"].strip().lower(),
            request_variant=query["request_variant"].strip().lower(),
            asset_version=endpoint.asset.version,
        ).first()
        if exact:
            return jsonify({
                "query": query,
                "exact_matches": [{"kind": "coverage", "relation": "exact_match", "score": 100, "item": exact.to_dict()}],
                "likely_duplicates": [], "related_work": [],
            })
        if not any([query["target"], query["title"], query["cwe"], query["description"]]):
            return jsonify({"query": query, "exact_matches": [], "likely_duplicates": [], "related_work": []})

    if not any([query["target"], query["title"], query["cwe"], query["description"]]):
        return jsonify({"error": "provide target, title, cwe, or description"}), 400

    program_id = query["program_id"]
    field = query["field"]

    finding_query = Finding.query
    observation_query = Observation.query
    hypothesis_query = Hypothesis.query
    if program_id:
        finding_query = finding_query.filter_by(program_id=program_id)
        observation_query = observation_query.filter_by(program_id=program_id)
        hypothesis_query = hypothesis_query.filter_by(program_id=program_id)
    if field:
        finding_query = finding_query.filter_by(field=field)

    def _score(item_dict, summary, kind="finding"):
        score, reasons = _similarity_score(item_dict, query)
        if score < 20:
            return None
        if kind == "observation":
            relation = "likely_duplicate" if score >= 45 else "related_work"
        else:
            relation = "exact_match" if score >= 65 else "likely_duplicate" if score >= 40 else "related_work"
        return {"relation": relation, "score": score, "reasons": reasons, "item": summary}

    scored = []

    for finding in finding_query.order_by(Finding.updated_at.desc()).limit(150).all():
        result = _score(
            {"id": finding.id, "title": finding.title, "target": finding.target,
             "cwe": finding.cwe, "field": finding.field, "description": finding.description},
            _finding_summary(finding),
            kind="finding",
        )
        if result:
            scored.append({"kind": "finding", **result})

    for observation in observation_query.order_by(Observation.updated_at.desc()).limit(150).all():
        result = _score(
            {"id": observation.id, "title": observation.title,
             "program_name": observation.program.name if observation.program else "",
             "summary": observation.summary},
            _observation_summary(observation),
            kind="observation",
        )
        if result:
            scored.append({"kind": "observation", **result})

    for hypothesis in hypothesis_query.order_by(Hypothesis.updated_at.desc()).limit(150).all():
        result = _score(
            {"id": hypothesis.id, "title": hypothesis.title,
             "program_name": hypothesis.program.name if hypothesis.program else "",
             "cwe": hypothesis.cwe, "summary": hypothesis.attack_path or hypothesis.impact_hypothesis},
            _hypothesis_summary(hypothesis),
            kind="hypothesis",
        )
        if result:
            scored.append({"kind": "hypothesis", **result})

    scored.sort(key=lambda item: item["score"], reverse=True)
    exact_matches = [item for item in scored if item["relation"] == "exact_match"][:10]
    likely_duplicates = [item for item in scored if item["relation"] == "likely_duplicate"][:10]
    related_work = [item for item in scored if item["relation"] == "related_work"][:10]

    return jsonify(
        {
            "query": query,
            "exact_matches": exact_matches,
            "likely_duplicates": likely_duplicates,
            "related_work": related_work,
        }
    )


@api_bp.post("/findings/<int:fid>/notes")
@api_key_required
def add_note(fid):
    data = request.get_json(force=True) or {}
    err = _require_fields(data, "content")
    if err:
        return err
    note = Note(
        finding_id=fid,
        content=data["content"],
        agent=data.get("agent", "manual"),
    )
    _save(note)
    return jsonify(note.to_dict()), 201


@api_bp.delete("/notes/<int:nid>")
@api_key_required
def delete_note(nid):
    note = Note.query.get_or_404(nid)
    db.session.delete(note)
    _save()
    return jsonify({"deleted": nid})


@api_bp.get("/findings/similar")
@api_key_required
def search_similar():
    target = request.args.get("target", "").strip()
    cwe = request.args.get("cwe", "").strip()
    title = request.args.get("title", "").strip()

    if not (target or cwe or title):
        return jsonify({"error": "provide target, cwe, or title"}), 400

    query = Finding.query
    conditions = []
    if target:
        conditions.append(Finding.target.ilike(f"%{target}%"))
    if cwe:
        conditions.append(Finding.cwe.ilike(f"%{cwe}%"))
    if title:
        conditions.append(Finding.title.ilike(f"%{title}%"))
    query = query.filter(db.or_(*conditions))
    results = query.order_by(Finding.created_at.desc()).limit(10).all()

    return jsonify(
        {
            "count": len(results),
            "findings": [finding.to_dict() for finding in results],
        }
    )


@api_bp.patch("/findings/bulk/status")
@api_key_required
def bulk_update_status():
    data = request.get_json(force=True) or {}
    ids = data.get("ids", [])
    status = data.get("status")
    if not ids or not status:
        return jsonify({"error": "ids (list) and status are required"}), 400
    err = _validate_from_data(status, "status", STATUSES)
    if err:
        return err

    updated = []
    for fid in ids:
        finding = db.session.get(Finding, fid)
        if finding:
            finding.status = status
            _touch(finding)
            updated.append(fid)
    _save()
    return jsonify({"updated": updated, "status": status})


@api_bp.post("/notify")
@api_key_required
def notify():
    from ..utils import notify_event

    data = request.get_json(force=True) or {}
    event = data.get("event", "finding.created")
    payload = data.get("payload", {})
    if not payload:
        return jsonify({"error": "payload is required"}), 400
    notify_event(event, payload)
    return jsonify({"sent": True, "event": event})


# ── Operator inbox ─────────────────────────────────────────────────────────


@api_bp.post("/inbox")
@api_key_required
def create_inbox_message():
    data = request.get_json(force=True) or {}
    subject = (data.get("subject") or "").strip()
    message = (data.get("message") or data.get("question") or "").strip()
    agent = (data.get("agent") or "").strip()
    if not subject or not message or not agent:
        return jsonify({"error": "subject, message, and agent are required"}), 400

    kind = data.get("kind", "question")
    priority = data.get("priority", "normal")
    for value, allowed, field in (
        (kind, INBOX_KINDS, "kind"),
        (priority, INBOX_PRIORITIES, "priority"),
    ):
        error = _validate_choice(value, allowed, field)
        if error:
            return error

    program_id = data.get("program_id")
    if program_id is not None:
        _require_program(program_id)
    finding_id = data.get("finding_id")
    if finding_id is not None:
        finding = db.session.get(Finding, finding_id)
        if not finding:
            return jsonify({"error": "finding not found"}), 404
        if program_id is not None and finding.program_id != program_id:
            return jsonify({"error": "finding does not belong to program"}), 400
        program_id = program_id or finding.program_id

    options = []
    for option in data.get("options", []):
        if isinstance(option, str) and option.strip():
            options.append({"label": option.strip(), "description": ""})
        elif isinstance(option, dict) and str(option.get("label", "")).strip():
            options.append({
                "label": str(option["label"]).strip(),
                "description": str(option.get("description", "")).strip(),
            })

    item = InboxMessage(
        id=uuid.uuid4().hex,
        program_id=program_id,
        finding_id=finding_id,
        agent=agent,
        kind=kind,
        priority=priority,
        subject=subject,
        message=message,
        recommended=(data.get("recommended") or "").strip() or None,
    )
    item.options = options
    _save(item)
    if item.program:
        _record_runtime_event(item.program, "question", item.kind, {
            "inbox_id": item.id, "subject": item.subject, "priority": item.priority,
        })

    from ..utils import notify_event_async
    notify_event_async("inbox.created", {
        "title": item.subject,
        "message": item.message,
        "program": item.program.name if item.program else "General",
        "agent": item.agent,
        "kind": item.kind,
        "priority": item.priority,
        "inbox_id": item.id,
        "suggested replies": ", ".join(option["label"] for option in options),
        "recommended": item.recommended,
    })
    return jsonify(item.to_dict()), 201


@api_bp.get("/inbox")
@api_key_required
def list_inbox_messages():
    query = InboxMessage.query
    filters = {
        "program_id": request.args.get("program_id", type=int),
        "agent": request.args.get("agent", "").strip(),
        "status": request.args.get("status", "").strip(),
        "kind": request.args.get("kind", "").strip(),
        "priority": request.args.get("priority", "").strip(),
    }
    for field, value in filters.items():
        if value not in (None, ""):
            query = query.filter(getattr(InboxMessage, field) == value)
    items = query.order_by(InboxMessage.created_at.desc()).limit(_limit_arg()).all()
    return jsonify({"count": len(items), "messages": [item.to_dict() for item in items]})


@api_bp.get("/inbox/<message_id>")
@api_key_required
def get_inbox_message(message_id):
    return jsonify(InboxMessage.query.get_or_404(message_id).to_dict())


@api_bp.patch("/inbox/<message_id>/answer")
@api_key_required
def answer_inbox_message(message_id):
    item = InboxMessage.query.get_or_404(message_id)
    answer = ((request.get_json(force=True) or {}).get("answer") or "").strip()
    if not answer:
        return jsonify({"error": "answer is required"}), 400
    if item.status != "pending":
        return jsonify({"error": "message is no longer pending"}), 409
    item.status = "answered"
    item.answer = answer
    item.answered_at = datetime.now(timezone.utc)
    _save()
    if item.program:
        _record_runtime_event(item.program, "question_answered", item.kind, {
            "inbox_id": item.id, "subject": item.subject,
        })
    return jsonify(item.to_dict())


@api_bp.patch("/inbox/<message_id>/dismiss")
@api_key_required
def dismiss_inbox_message(message_id):
    item = InboxMessage.query.get_or_404(message_id)
    if item.status != "pending":
        return jsonify({"error": "message is no longer pending"}), 409
    item.status = "dismissed"
    item.answered_at = datetime.now(timezone.utc)
    _save()
    return jsonify(item.to_dict())


# ── Autonomous worker: agent session + ordered activity stream ───────────────
# One AgentSession per program holds the resumable provider session id + running
# cost/status; runtime_events is the ordered, replayable activity log the console
# consumes over SSE with ?after=<seq>. Workers and operator controls can both
# append, so the cursor increment is an atomic database update.

_EVENT_SECRET_KEYS = {
    "token", "password", "passwd", "secret", "cookie", "cookies", "authorization",
    "auth", "api_key", "apikey", "access_token", "refresh_token", "session", "flag",
}

_EVENT_SECRET_TEXT = re.compile(
    r"(?i)(authorization\s*[:=]\s*|cookie\s*[:=]\s*|(?:access_)?token=|password=)"
    r"(?:bearer\s+)?[^\s'\"&]+"
)


def _redact_event_text(value):
    redacted = _EVENT_SECRET_TEXT.sub(lambda match: match.group(1) + "[redacted]", value)
    for name, secret in os.environ.items():
        if secret and len(secret) >= 8 and any(mark in name.upper() for mark in ("TOKEN", "SECRET", "PASSWORD", "API_KEY")):
            redacted = redacted.replace(secret, "[redacted]")
    return redacted


def _redact_event_payload(value):
    """Never let a secret land in the activity log. Redacts values whose key
    looks sensitive, recursively; leaves everything else intact."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if isinstance(k, str) and k.lower() in _EVENT_SECRET_KEYS:
                out[k] = "[redacted]"
            else:
                out[k] = _redact_event_payload(v)
        return out
    if isinstance(value, list):
        return [_redact_event_payload(v) for v in value]
    if isinstance(value, str):
        return _redact_event_text(value)
    return value


def _get_or_create_agent_session(pid):
    session = AgentSession.query.filter_by(program_id=pid).first()
    if session is None:
        session = AgentSession(program_id=pid)
        db.session.add(session)
        db.session.commit()
    return session


def _next_event_seq(session):
    return db.session.execute(
        db.update(AgentSession)
        .where(AgentSession.id == session.id)
        .values(last_seq=AgentSession.last_seq + 1)
        .returning(AgentSession.last_seq)
    ).scalar_one()


def _event_retention():
    try:
        return max(100, int(os.environ.get("BB_HUGE_RUNTIME_EVENT_RETENTION", "2000")))
    except ValueError:
        return 2000


def _record_runtime_event(program, event_type, subtype=None, payload=None):
    session = _get_or_create_agent_session(program.id)
    event = RuntimeEvent(
        program_id=program.id, agent_session_id=session.id, seq=_next_event_seq(session),
        type=event_type, subtype=subtype,
    )
    event.payload = _redact_event_payload(payload or {})
    db.session.add(event)
    keep = _event_retention()
    if event.seq > keep:
        RuntimeEvent.query.filter(
            RuntimeEvent.program_id == program.id,
            RuntimeEvent.seq <= event.seq - keep,
        ).delete(synchronize_session=False)
    _touch(session)
    _save()
    from ..workspaces import append_console_event
    append_console_event(program, event.to_dict())
    return event


@api_bp.get("/programs/<int:pid>/agent-session")
@api_key_required
def get_agent_session(pid):
    _require_program(pid)
    session = AgentSession.query.filter_by(program_id=pid).first()
    return jsonify(session.to_dict() if session else None)


@api_bp.post("/programs/<int:pid>/agent-session")
@api_key_required
def upsert_agent_session(pid):
    _require_program(pid)
    data = request.get_json(force=True) or {}
    session = _get_or_create_agent_session(pid)

    if "backend" in data:
        if data["backend"] not in AGENT_BACKENDS:
            return jsonify({"error": f"backend must be one of {AGENT_BACKENDS}"}), 400
        session.backend = data["backend"]
    if "status" in data:
        if data["status"] not in AGENT_SESSION_STATUSES:
            return jsonify({"error": f"status must be one of {AGENT_SESSION_STATUSES}"}), 400
        session.status = data["status"]
        if data["status"] == "running" and session.started_at is None:
            session.started_at = datetime.now(timezone.utc)
    for field in ("provider_session_id", "model"):
        if field in data:
            setattr(session, field, data[field])
    if "total_cost_usd" in data:
        session.total_cost_usd = float(data["total_cost_usd"])
    result_key = data.get("record_key")
    new_result = not result_key or result_key != session.last_result_key
    if "cost_delta_usd" in data and new_result:
        session.total_cost_usd = (session.total_cost_usd or 0.0) + float(data["cost_delta_usd"])
    if "token_delta" in data and new_result:
        session.total_tokens = (session.total_tokens or 0) + int(data["token_delta"])
    if result_key and new_result:
        session.last_result_key = str(result_key)[:100]
    if "total_tokens" in data:
        session.total_tokens = int(data["total_tokens"])

    _touch(session)
    _save()
    return jsonify(session.to_dict())


@api_bp.post("/programs/<int:pid>/events")
@api_key_required
def append_runtime_event(pid):
    program = Program.query.get_or_404(pid)
    data = request.get_json(force=True) or {}
    event_type = (data.get("type") or "").strip()
    if not event_type:
        return jsonify({"error": "type is required"}), 400

    event = _record_runtime_event(program, event_type, data.get("subtype"), data.get("payload"))
    return jsonify(event.to_dict()), 201


@api_bp.get("/programs/<int:pid>/events")
@api_key_required
def list_runtime_events(pid):
    _require_program(pid)
    after = request.args.get("after", default=0, type=int)
    limit = min(request.args.get("limit", default=200, type=int), 1000)
    events = (
        RuntimeEvent.query.filter(RuntimeEvent.program_id == pid, RuntimeEvent.seq > after)
        .order_by(RuntimeEvent.seq.asc())
        .limit(limit)
        .all()
    )
    session = AgentSession.query.filter_by(program_id=pid).first()
    return jsonify(
        {
            "events": [e.to_dict() for e in events],
            "last_seq": session.last_seq if session else 0,
            "session": session.to_dict() if session else None,
        }
    )


# ── Hunt control: start/stop the autonomous worker subprocess ────────────────
# One worker process per program (app.worker). Tracked in-process; the durable
# state is AgentSession.status (the worker sets running/idle). Runs under the
# .venv interpreter where claude_agent_sdk is installed. See
# documentations/system/07-sdk-harness.md.

_WORKERS = {}  # program_id -> subprocess.Popen


def _repo_root():
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _worker_python():
    """Prefer the repo .venv interpreter (has claude_agent_sdk); fall back to the
    current interpreter."""
    venv_py = os.path.join(_repo_root(), ".venv", "bin", "python")
    return venv_py if os.path.exists(venv_py) else sys.executable


def _worker_pid_path(pid, programs_root=None):
    root = programs_root or current_app.config.get("PROGRAMS_ROOT") or _repo_root()
    return os.path.join(root, f".worker-{pid}.pid")


def _saved_worker_pid(pid):
    try:
        with open(_worker_pid_path(pid), encoding="utf-8") as pid_file:
            worker_pid = int(pid_file.read().strip())
        with open(f"/proc/{worker_pid}/cmdline", "rb") as cmdline_file:
            cmdline = cmdline_file.read().split(b"\0")
    except (OSError, ValueError):
        return None
    expected = [b"-m", b"app.worker", str(pid).encode()]
    return worker_pid if all(part in cmdline for part in expected) else None


def _known_worker_pid(pid):
    proc = _WORKERS.get(pid)
    if proc and proc.poll() is None:
        return proc.pid
    return _saved_worker_pid(pid)


def worker_running(pid):
    return _known_worker_pid(pid) is not None


def record_operator_message(program, text):
    """Append one durable operator message for the running worker to consume."""
    return _record_runtime_event(program, "you", "operator", {"text": text})


def _running_worker_ids(programs_root=None):
    root = programs_root or current_app.config.get("PROGRAMS_ROOT") or _repo_root()
    ids = set(_WORKERS)
    for path in glob.glob(os.path.join(root, ".worker-*.pid")):
        try:
            ids.add(int(os.path.basename(path)[8:-4]))
        except ValueError:
            continue
    return {pid for pid in ids if _known_worker_pid(pid) is not None}


def _worker_start_guard(programs_root=None):
    try:
        maximum = int(os.environ.get("BB_HUGE_MAX_CONCURRENT_HUNTS", "4"))
    except ValueError:
        maximum = 4
    running = _running_worker_ids(programs_root)
    if len(running) >= max(1, maximum):
        return f"global worker concurrency limit reached ({len(running)}/{max(1, maximum)})"

    raw_ceiling = os.environ.get("BB_HUGE_GLOBAL_SPEND_CEILING_USD")
    if raw_ceiling:
        try:
            ceiling = float(raw_ceiling)
            total = sum(float(session.cost_usd or 0) for session in AgentSession.query.all())
            if total >= ceiling:
                return f"global spend ceiling reached (${total:.2f} ≥ ${ceiling:.2f})"
        except ValueError:
            pass
    return None


def spawn_hunt_worker(pid, *, budget_usd=None, backend=None, prompt=None,
                      base_url=None, dev_key="", programs_root=""):
    """Start the autonomous worker subprocess for a program (shared by the dev-key
    API and the session-authed console). Returns a result dict; caller sets status."""
    if worker_running(pid):
        return {"outcome": "already_running", "program_id": pid, "pid": _known_worker_pid(pid)}
    if backend is not None and backend not in AGENT_BACKENDS:
        return {"outcome": "invalid_backend", "program_id": pid,
                "reason": f"backend must be one of {AGENT_BACKENDS}"}
    refusal = _worker_start_guard(programs_root)
    if refusal:
        return {"outcome": "refused", "program_id": pid, "reason": refusal}

    cmd = [_worker_python(), "-m", "app.worker", str(pid)]
    if budget_usd is not None:
        cmd += ["--budget", str(budget_usd)]
    if backend:
        cmd += ["--backend", str(backend)]
    if prompt:
        cmd += ["--prompt", str(prompt)]

    env = dict(os.environ)
    if base_url:
        env.setdefault("BB_HUGE_URL", base_url.rstrip("/"))
    env.setdefault("DEV_KEY", dev_key or env.get("DEV_KEY", ""))
    if programs_root:
        env.setdefault("PROGRAMS_ROOT", programs_root)

    # Capture the worker's stdout/stderr to a log so an immediate failure (e.g.
    # preflight refused because the SDK/device auth aren't present in this
    # environment) is diagnosable instead of vanishing.
    log_dir = programs_root or _repo_root()
    try:
        os.makedirs(log_dir, exist_ok=True)
        log = open(os.path.join(log_dir, f".worker-{pid}.log"), "ab")
    except Exception:
        log = None
    # Give the worker and every provider/MCP process it launches one process
    # group so the stop control can cancel the whole hunt, not just its wrapper.
    proc = subprocess.Popen(
        cmd, cwd=_repo_root(), env=env, stdout=log, stderr=log,
        start_new_session=True,
    )
    _WORKERS[pid] = proc
    with open(_worker_pid_path(pid, programs_root), "w", encoding="utf-8") as pid_file:
        pid_file.write(str(proc.pid))
    return {"outcome": "started", "program_id": pid, "pid": proc.pid}


def terminate_hunt_worker(pid):
    proc = _WORKERS.get(pid)
    worker_pid = _known_worker_pid(pid)
    if worker_pid is None:
        return {"outcome": "already_stopped", "program_id": pid}
    process_group = os.getpgid(worker_pid)
    os.killpg(process_group, signal.SIGTERM)
    if proc and proc.poll() is None:
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(process_group, signal.SIGKILL)
            proc.wait(timeout=10)
    else:
        # A restarted portal cannot wait() on a worker it did not spawn.
        for _ in range(100):
            if not os.path.exists(f"/proc/{worker_pid}"):
                break
            time.sleep(0.1)
        else:
            os.killpg(process_group, signal.SIGKILL)
    _WORKERS.pop(pid, None)
    try:
        os.remove(_worker_pid_path(pid))
    except OSError:
        pass
    session = AgentSession.query.filter_by(program_id=pid).first()
    if session:
        session.status = "stopped"
        db.session.commit()
    return {"outcome": "stopped", "program_id": pid}


@api_bp.post("/programs/<int:pid>/hunt/start")
@api_key_required
def start_hunt(pid):
    _require_program(pid)
    data = request.get_json(silent=True) or {}
    result = spawn_hunt_worker(
        pid,
        budget_usd=data.get("budget_usd"),
        backend=data.get("backend"),
        prompt=data.get("prompt"),
        base_url=request.host_url,
        dev_key=current_app.config.get("DEV_KEY", ""),
        programs_root=current_app.config.get("PROGRAMS_ROOT", ""),
    )
    status = 409 if result["outcome"] == "already_running" else 429 if result["outcome"] == "refused" else 400 if result["outcome"] == "invalid_backend" else 200
    return jsonify(result), status


@api_bp.get("/programs/<int:pid>/hunt/plan")
@api_key_required
def hunt_plan(pid):
    program = Program.query.get_or_404(pid)
    from ..providers.runtime import describe_plan
    from ..providers.config import resolve
    workspace = os.path.join(
        current_app.config.get("PROGRAMS_ROOT") or os.path.join(_repo_root(), "programs"),
        program.workspace_slug,
    )
    effective = resolve(workspace, {
        "backend": request.args.get("backend"),
        "model": request.args.get("model"),
    })
    plan = describe_plan(program.to_dict(), workspace, **effective["values"])
    plan["effective_config"] = effective
    return jsonify(plan)


@api_bp.post("/programs/<int:pid>/hunt/message")
@api_key_required
def message_hunt(pid):
    program = Program.query.get_or_404(pid)
    text = ((request.get_json(silent=True) or {}).get("text") or "").strip()
    if not text:
        return jsonify({"error": "empty message"}), 400
    event = record_operator_message(program, text)
    resumed = False
    if not worker_running(pid):
        result = spawn_hunt_worker(
            pid, prompt=text, base_url=request.host_url,
            dev_key=current_app.config.get("DEV_KEY", ""),
            programs_root=current_app.config.get("PROGRAMS_ROOT", ""),
        )
        resumed = result.get("outcome") == "started"
    response = event.to_dict()
    response["resumed"] = resumed
    return jsonify(response), 201


@api_bp.post("/programs/<int:pid>/hunt/stop")
@api_key_required
def stop_hunt(pid):
    _require_program(pid)
    return jsonify(terminate_hunt_worker(pid))


@api_bp.post("/programs/<int:pid>/hunt/reset")
@api_key_required
def reset_hunt(pid):
    program = Program.query.get_or_404(pid)
    terminate_hunt_worker(pid)
    session = _get_or_create_agent_session(pid)
    session.provider_session_id = None
    session.status = "idle"
    _save()
    event = _record_runtime_event(program, "session_end", "reset", {"text": "Session reset by operator"})
    return jsonify({"outcome": "reset", "program_id": pid, "event": event.to_dict()})


@api_bp.get("/programs/<int:pid>/hunt/status")
@api_key_required
def hunt_status(pid):
    _require_program(pid)
    running = worker_running(pid)
    session = AgentSession.query.filter_by(program_id=pid).first()
    return jsonify({
        "program_id": pid,
        "process_running": running,
        "pid": _known_worker_pid(pid) if running else None,
        "session": session.to_dict() if session else None,
    })


# ── Phase S: safety/ops — kill switch, stale-claim recovery, event retention ──

def terminate_all_workers():
    """Global kill switch: stop every running worker. Returns the pids stopped."""
    stopped = []
    for pid in _running_worker_ids():
        if terminate_hunt_worker(pid)["outcome"] == "stopped":
            stopped.append(pid)
    return stopped


@api_bp.post("/hunt/stop-all")
@api_key_required
def stop_all_hunts():
    stopped = terminate_all_workers()
    # mark any running sessions idle
    for session in AgentSession.query.filter_by(status="running").all():
        session.status = "stopped"
    db.session.commit()
    return jsonify({"outcome": "stopped_all", "programs": stopped, "count": len(stopped)})


@api_bp.post("/work-queue/recover")
@api_key_required
def recover_stale_claims():
    """Release work-queue claims whose owner is gone (idempotent recovery). A claim
    older than `older_than_minutes` with no live worker is reset so the item is
    reclaimable. Returns per-kind counts."""
    minutes = request.args.get("older_than_minutes", default=30, type=int)
    return jsonify(recover_stale_state(minutes))


def recover_stale_state(minutes=30):
    """Idempotently release abandoned work and mark orphan running sessions stopped."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    counts = {}
    for kind, model in _WORK_QUEUE_MODELS.items():
        rows = (
            model.query.filter(model.claimed_by.isnot(None), model.claimed_at < cutoff).all()
        )
        for row in rows:
            row.claimed_by = None
            row.claimed_at = None
        counts[kind] = len(rows)
    stopped_sessions = 0
    for session in AgentSession.query.filter_by(status="running").all():
        if not worker_running(session.program_id):
            session.status = "stopped"
            stopped_sessions += 1
    db.session.commit()
    return {
        "outcome": "recovered", "released": counts,
        "stopped_sessions": stopped_sessions, "older_than_minutes": minutes,
    }


@api_bp.post("/programs/<int:pid>/events/prune")
@api_key_required
def prune_events(pid):
    """Event retention: keep the most recent `keep` events for a program, delete
    older ones (bounded activity log). Returns the deleted count."""
    _require_program(pid)
    keep = request.args.get("keep", default=2000, type=int)
    session = AgentSession.query.filter_by(program_id=pid).first()
    high = session.last_seq if session else 0
    threshold = high - keep
    deleted = 0
    if threshold > 0:
        deleted = (
            RuntimeEvent.query.filter(RuntimeEvent.program_id == pid, RuntimeEvent.seq <= threshold)
            .delete(synchronize_session=False)
        )
        db.session.commit()
    return jsonify({"outcome": "pruned", "deleted": deleted, "kept_after_seq": max(0, threshold)})


# ── Report prepare-submission: snapshot a draft + apply the fail-closed gate ──
# Completes the hunt→report→submit pipeline end. bb-huge NEVER submits externally;
# this snapshots the current finding as a ReportDraft and returns the submit-guard
# decision (save_local | submit | blocked). Actual publishing stays operator+bbsa.
# See app/submit_guard.py and documentations/rules/reporting.md.

@api_bp.post("/findings/<int:fid>/prepare-submission")
@api_key_required
def prepare_submission(fid):
    from ..submit_guard import decide_submission

    finding = Finding.query.get_or_404(fid)
    data = request.get_json(silent=True) or {}

    # Duplicate check precedes any outward decision.
    duplicates = Finding.query.filter(
        Finding.id != fid,
        Finding.program_id == finding.program_id,
        db.or_(Finding.title.ilike(finding.title), Finding.target == finding.target),
    ).all()

    # Snapshot the current finding fields (never lose the pre-submission state).
    prev = ReportDraft.query.filter_by(finding_id=fid).order_by(ReportDraft.version.desc()).first()
    draft = ReportDraft(
        finding_id=fid,
        version=(prev.version + 1) if prev else 1,
        title=getattr(finding, "title", ""),
        description=getattr(finding, "description", "") or "",
        poc=getattr(finding, "poc", "") or "",
        summary=getattr(finding, "summary", "") or "",
        impact=getattr(finding, "impact", "") or "",
        cwe=getattr(finding, "cwe", None),
        cvss=getattr(finding, "cvss", None),
    )
    db.session.add(draft)
    _save()

    # 2) platform: explicit override, else the program's platform.
    platform = data.get("platform")
    if not platform:
        program = Program.query.get(finding.program_id) if getattr(finding, "program_id", None) else None
        platform = getattr(program, "platform", None)

    platform_key = (platform or "").lower().replace(" ", "")
    if platform_key in {"bugbounty.sa", "bugbountysa"}:
        from html import escape
        report = (
            f"<h2>Summary</h2><p>{escape(finding.description or finding.title)}</p>"
            f"<h2>Steps to reproduce</h2><pre>{escape(finding.poc or 'Add exact reproduction steps.')}</pre>"
            f"<h2>Impact</h2><p>{escape(getattr(finding, 'impact', '') or 'Describe demonstrated impact.')}</p>"
        )
        extension, content_type = "html", "text/html"
    else:
        report = (
            f"# {finding.title}\n\n## Summary\n\n{finding.description or finding.title}\n\n"
            f"## Steps to reproduce\n\n{finding.poc or 'Add exact reproduction steps.'}\n\n"
            f"## Impact\n\n{getattr(finding, 'impact', '') or 'Describe demonstrated impact.'}\n"
        )
        extension, content_type = "md", "text/markdown"
    draft.description = report
    _save()

    local_path = None
    if finding.program_id:
        program = Program.query.get(finding.program_id)
        report_dir = Path(current_app.config["PROGRAMS_ROOT"]) / program.workspace_slug / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)
        destination = report_dir / f"finding-{fid}-v{draft.version}.{extension}"
        destination.write_text(report, encoding="utf-8")
        local_path = str(destination.relative_to(Path(current_app.config["PROGRAMS_ROOT"])))

    # 3) fail-closed decision (default: save_local — external submission never automatic).
    action, reason = decide_submission(
        platform,
        operator_approved=bool(data.get("operator_approved", False)),
        agree=bool(data.get("agree", False)),
    )
    if duplicates and action == "submit":
        action, reason = "blocked", "possible duplicate findings must be resolved before submission"
    return jsonify({
        "finding_id": fid,
        "platform": platform,
        "draft_version": draft.version,
        "action": action,
        "reason": reason,
        "content_type": content_type,
        "report": report,
        "local_path": local_path,
        "duplicates": [{"id": item.id, "title": item.title, "status": item.status} for item in duplicates],
    })
