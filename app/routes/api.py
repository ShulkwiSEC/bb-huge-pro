import json
import hashlib
import mimetypes
import os
from pathlib import Path
import threading
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Blueprint, current_app, jsonify, request, send_file
from werkzeug.utils import secure_filename

from .. import db
from ..services import mailclient
from ..services import cve_lookup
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
    NEGATIVE_STATUSES,
    PLATFORMS,
    RECON_CATEGORIES,
    RESOLUTION_CODES,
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
    ProgramWebhook,
    ReconEntry,
    PipelineJob,
    TargetContext,
    Credential,
    CoverageCheck,
    AlertRule,
    ReportDraft,
    VulnerabilityEvaluation,
    EvaluationTestRun,
    RemediationRecord,
    RetestRecord,
    VulnerabilityLifecycleEvent,
    WebhookCallback,
    ReportRating,
)
from ..services import report_intelligence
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


def _header_text(headers, name):
    value = headers.get(name) if isinstance(headers, dict) else None
    return ", ".join(map(str, value)) if isinstance(value, list) else value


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


def _surface_link_problem(program_id, asset_id=None, endpoint_id=None):
    asset = db.session.get(Asset, asset_id) if asset_id else None
    endpoint = db.session.get(Endpoint, endpoint_id) if endpoint_id else None
    if asset_id and (not asset or asset.program_id != program_id):
        return jsonify({"error": "asset_id does not belong to this program"}), 400
    if endpoint_id and (not endpoint or endpoint.asset.program_id != program_id):
        return jsonify({"error": "endpoint_id does not belong to this program"}), 400
    if endpoint and asset and endpoint.asset_id != asset.id:
        return jsonify({"error": "endpoint_id does not belong to asset_id"}), 400
    return None


def _validate_report_path(program, report_path):
    """Resolve report_path against program's workspace. Returns an error response or None."""
    if program is None:
        return jsonify({"error": {
            "code": "INVALID_REPORT_PATH",
            "message": "report_path requires a program_id to resolve a workspace.",
        }}), 400
    from ..workspaces import resolve_report_path
    try:
        resolve_report_path(program, report_path)
    except ValueError as exc:
        return jsonify({"error": {"code": "INVALID_REPORT_PATH", "message": str(exc)}}), 400
    return None


def _report_draft(finding, draft_id=None):
    if draft_id:
        return ReportDraft.query.filter_by(id=draft_id, finding_id=finding.id).first()
    return ReportDraft.query.filter_by(finding_id=finding.id).order_by(ReportDraft.version.desc()).first()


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


def _refresh_program_workspace(pid):
    """Collect committed program changes for one export after the response."""
    from flask import g
    g.workspace_program_ids = getattr(g, "workspace_program_ids", set()) | {pid}


def _finding_summary(finding):
    from ..services.evaluation import current_evaluation_summary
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
        "current_evaluation": current_evaluation_summary(finding),
    }


def _observation_summary(observation):
    from ..services.evaluation import current_evaluation_summary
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
        "current_evaluation": current_evaluation_summary(observation),
        "updated_at": observation.updated_at.isoformat()
        if observation.updated_at
        else None,
    }


def _hypothesis_summary(hypothesis):
    from ..services.evaluation import current_evaluation_summary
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
        "current_evaluation": current_evaluation_summary(hypothesis),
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
            "vulnerability_evaluation": True,
        }
    })


@api_bp.get("/stats")
@api_key_required
def get_stats():
    field_filter = request.args.get("field", "").strip()
    query = db.session.query(Finding.field, Finding.severity, Finding.status, Finding.agent,
                             db.func.count(Finding.id))
    if field_filter:
        query = query.filter(Finding.field == field_filter)
    rows = query.group_by(Finding.field, Finding.severity, Finding.status, Finding.agent)
    result = {"total": 0, "by_severity": dict.fromkeys(SEVERITIES, 0),
              "by_status": dict.fromkeys(STATUSES, 0), "by_agent": dict.fromkeys(AGENTS, 0),
              "by_field": {field: {"total": 0, "by_severity": dict.fromkeys(SEVERITIES, 0),
                                   "by_status": dict.fromkeys(STATUSES, 0)}
                           for field in ([field_filter] if field_filter else FIELDS)}}
    for field, severity, status, agent, count in rows:
        result["total"] += count
        for dimension, value in (("by_severity", severity), ("by_status", status), ("by_agent", agent)):
            if value in result[dimension]:
                result[dimension][value] += count
        if field in result["by_field"]:
            item = result["by_field"][field]
            item["total"] += count
            if severity in item["by_severity"]:
                item["by_severity"][severity] += count
            if status in item["by_status"]:
                item["by_status"][status] += count
    return jsonify(result)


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
    if status not in {"discovered", "debugging"}:
        return jsonify({
            "error": {
                "code": "EVALUATION_REQUIRED",
                "message": "New findings start in DRAFT/discovered; mature states require the transition engine.",
                "fix": "Create the finding, record test runs and a report draft, then run vuln-eval-2.",
                "transient": False,
            },
            "required_decision": "READY_FOR_SUBMISSION",
        }), 409

    confidence = data.get("confidence", "high")
    err = _validate_from_data(confidence, "confidence", CONFIDENCE_LEVELS)
    if err:
        return err

    field = data.get("field", "web")
    err = _validate_from_data(field, "field", FIELDS)
    if err:
        return err

    hypothesis_id = data.get("hypothesis_id")
    agent = data.get("agent", "manual")
    import_reason = data.get("manual_import_reason")
    if not hypothesis_id and (not isinstance(import_reason, str) or not import_reason.strip()):
        return jsonify({
            "error": {
                "code": "SIGNAL_PIPELINE_REQUIRED",
                "message": "Finding creation requires an approved hypothesis or explicit unvalidated import provenance.",
                "fix": "Promote an approved hypothesis. For a legacy/manual record only, supply manual_import_reason; the import remains an unvalidated draft.",
                "transient": False,
            }
        }), 409
    hypothesis = None
    if hypothesis_id:
        from ..services.evaluation import hypothesis_promotion_problem
        hypothesis = Hypothesis.query.get_or_404(hypothesis_id)
        if data.get("program_id") and hypothesis.program_id != data["program_id"]:
            return jsonify({"error": "hypothesis_id does not belong to program_id"}), 400
        problem = hypothesis_promotion_problem(hypothesis)
        if problem:
            return jsonify(problem), 409

    # The workspace report file is now the single source of truth for report
    # content; description/poc in the request body are ignored rather than
    # rejected, so a stray legacy caller mid-migration does not 500.
    program_id = hypothesis.program_id if hypothesis_id else data.get("program_id") or None
    report_path = data.get("report_path") or (hypothesis.report_path if hypothesis else None)
    if report_path:
        err = _validate_report_path(Program.query.get(program_id) if program_id else None, report_path)
        if err:
            return err
    elif program_id:
        return jsonify({"error": {
            "code": "REPORT_PATH_REQUIRED",
            "message": "A program-linked finding requires a report_path pointing at the written workspace file.",
            "fix": "Write the full report to programs/<slug>/findings/<slug>.md first, then pass its path.",
        }}), 400

    finding = Finding(
        title=data["title"].strip(),
        target=data["target"].strip(),
        platform=data.get("platform", "private"),
        field=field,
        severity=severity,
        status="discovered",
        agent=agent,
        cwe=data.get("cwe") or None,
        cvss=_parse_float(data.get("cvss")),
        confidence=confidence,
        report_path=report_path,
        victory_message=data.get("victory_message", ""),
        program_id=program_id,
        hypothesis_id=hypothesis_id or None,
        related_finding_ids=_parse_id_list(data.get("related_finding_ids")),
        tags=data.get("tags", []),
    )
    db.session.add(finding)
    db.session.flush()
    if not hypothesis_id:
        db.session.add(Note(finding_id=finding.id, agent=agent, content=(
            "Manual/import provenance — DRAFT — NOT VALIDATED. "
            "This record has no approved hypothesis and is not a confirmed finding.\n\n"
            + import_reason.strip()
        )))
    if status == "debugging":
        from ..services.vuln_eval import apply_legacy_status
        apply_legacy_status(finding, "debugging", agent, "api", commit=False)
    _save()
    from ..utils import notify_finding_created
    notify_finding_created(finding)
    _check_alert_rules("finding.created", {
        "title": finding.title,
        "severity": finding.severity,
        "status": finding.status,
        "target": finding.target,
        "finding_id": finding.id,
    }, finding.program_id)
    if finding.program_id:
        _refresh_program_workspace(finding.program_id)
    return jsonify(finding.to_dict()), 201


@api_bp.patch("/findings/<int:fid>")
@api_key_required
def update_finding(fid):
    finding = Finding.query.get_or_404(fid)
    data = request.get_json(force=True) or {}
    previous_program_id = finding.program_id

    # Track which report fields changed for notification
    report_fields = {"title", "report_path", "victory_message", "cwe", "cvss", "severity"}
    changed_fields = [f for f in report_fields if f in data and data[f] != getattr(finding, f, None)]

    # description/poc are legacy columns; the workspace report file (report_path)
    # is the source of truth now, so stray description/poc in the body are ignored.
    _apply_fields(finding, data, [
        "title", "target", "platform", "field", "agent", "cwe",
        "victory_message",
    ])

    if "program_id" in data:
        program_id = data["program_id"]
        if isinstance(program_id, bool) or not isinstance(program_id, int) or program_id <= 0:
            return jsonify({"error": "program_id must be a positive integer"}), 400
        _require_program(program_id)
        finding.program_id = program_id

    hypothesis_for_report = None
    if "hypothesis_id" in data:
        hypothesis_id = data["hypothesis_id"]
        if hypothesis_id:
            from ..services.evaluation import hypothesis_promotion_problem
            hypothesis_for_report = Hypothesis.query.get_or_404(hypothesis_id)
            if hypothesis_for_report.program_id != finding.program_id:
                return jsonify({"error": "hypothesis_id does not belong to program_id"}), 400
            problem = hypothesis_promotion_problem(hypothesis_for_report)
            if problem:
                return jsonify(problem), 409
        finding.hypothesis_id = hypothesis_id or None

    if "report_path" in data or hypothesis_for_report is not None:
        report_path = data.get("report_path") or (
            hypothesis_for_report.report_path if hypothesis_for_report else None
        )
        if report_path:
            program = db.session.get(Program, finding.program_id) if finding.program_id else None
            err = _validate_report_path(program, report_path)
            if err:
                return err
            finding.report_path = report_path
        elif "report_path" in data:
            finding.report_path = None

    for field, allowed in [
        ("severity", SEVERITIES),
        ("status", STATUSES),
        ("confidence", CONFIDENCE_LEVELS),
    ]:
        if field in data:
            err = _validate_from_data(data, field, allowed)
            if err:
                return err
            if field == "status":
                from ..services.vuln_eval import EvaluationV2Error, apply_legacy_status
                try:
                    apply_legacy_status(finding, data[field], data.get("actor") or "manual", "api", commit=False)
                except EvaluationV2Error as exc:
                    return jsonify({"error": {"code": exc.code, "message": str(exc), "details": exc.details}}), 409
            else:
                if field == "severity" and finding.lifecycle_state != "DRAFT":
                    return jsonify({"error": {"code": "SEVERITY_EVALUATION_REQUIRED",
                                              "message": "Severity changes after submission require vuln-eval-2 evidence."}}), 409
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
    if previous_program_id and previous_program_id != finding.program_id:
        _refresh_program_workspace(previous_program_id)
    if finding.program_id:
        _refresh_program_workspace(finding.program_id)

    # Notify on report rewrite (field changes to title, description, poc, etc.)
    if changed_fields:
        from ..utils import notify_finding_updated
        notify_finding_updated(finding, changed_fields)
        _check_alert_rules("finding.updated", {
            "title": finding.title,
            "severity": finding.severity,
            "status": finding.status,
            "target": finding.target,
            "finding_id": finding.id,
            "updated_fields": ", ".join(changed_fields),
        }, finding.program_id)

    return jsonify(finding.to_dict())


def _apply_resolution(finding, new_status, data):
    """Record why a finding was rejected so future similar findings can be warned.
    Only meaningful for negative statuses; a positive status clears any prior code."""
    if "resolution_code" not in data and "resolution_note" not in data:
        if new_status not in NEGATIVE_STATUSES:
            finding.resolution_code = None
            finding.resolution_note = None
        return None
    code = data.get("resolution_code")
    if code is not None:
        if new_status not in NEGATIVE_STATUSES:
            return jsonify({"error": f"resolution_code only applies to {NEGATIVE_STATUSES}"}), 400
        if code not in RESOLUTION_CODES:
            return jsonify({"error": f"resolution_code must be one of {RESOLUTION_CODES}"}), 400
    finding.resolution_code = code
    finding.resolution_note = data.get("resolution_note") or None
    return None


@api_bp.patch("/findings/<int:fid>/status")
@api_key_required
def update_status(fid):
    from ..services.vuln_eval import EvaluationV2Error, apply_legacy_status

    finding = Finding.query.get_or_404(fid)
    data = request.get_json(force=True) or {}
    new_status = data.get("status")
    err = _validate_from_data(new_status, "status", STATUSES)
    if err:
        return err
    resolution_err = _apply_resolution(finding, new_status, data)
    if resolution_err:
        return resolution_err
    old_status = finding.status
    try:
        apply_legacy_status(finding, new_status, data.get("actor") or "manual", "api", commit=False)
    except EvaluationV2Error as exc:
        return jsonify({"error": {"code": exc.code, "message": str(exc), "details": exc.details}}), 409
    _touch(finding)
    _save()
    if finding.program_id:
        _refresh_program_workspace(finding.program_id)

    # Notify on status transitions
    from ..utils import notify_finding_status_changed, notify_finding_confirmed
    payload = {
        "title": finding.title,
        "severity": finding.severity,
        "status": finding.status,
        "target": finding.target,
        "finding_id": finding.id,
        "old_status": old_status,
    }
    _check_alert_rules("finding.status_changed", payload, finding.program_id)
    notify_finding_status_changed(finding, old_status)
    if new_status == "confirmed":
        _check_alert_rules("finding.confirmed", payload, finding.program_id)
        notify_finding_confirmed(finding)
    elif new_status == "reported":
        _check_alert_rules("finding.reported", payload, finding.program_id)

    return jsonify({"id": finding.id, "status": finding.status})


@api_bp.delete("/findings/<int:fid>")
@api_key_required
def delete_finding(fid):
    finding = Finding.query.get_or_404(fid)
    program_id = finding.program_id
    db.session.delete(finding)
    _save()
    if program_id:
        _refresh_program_workspace(program_id)
    return jsonify({"deleted": fid})


# ── Report Ratings & Exemplar Intelligence ────────────────────────────────────


@api_bp.post("/findings/<int:fid>/ratings")
@api_key_required
def create_finding_rating(fid):
    finding = Finding.query.get_or_404(fid)
    data = request.get_json(force=True) or {}
    stars = data.get("stars")
    if isinstance(stars, bool) or not isinstance(stars, int) or stars < 1 or stars > 5:
        return jsonify({"error": "stars must be an integer between 1 and 5"}), 400

    reason = str(data.get("reason") or "").strip()
    if not reason:
        return jsonify({"error": "reason is required and cannot be empty"}), 400

    tags = data.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    elif not isinstance(tags, list):
        tags = []

    section_ratings = data.get("section_ratings") or {}
    if not isinstance(section_ratings, dict):
        section_ratings = {}

    author = str(data.get("author") or "operator").strip() or "operator"

    rating = ReportRating(
        finding_id=finding.id,
        stars=stars,
        reason=reason,
        author=author,
    )
    rating.tags = tags
    rating.section_ratings = section_ratings

    db.session.add(rating)
    _save()

    # If rated 5 stars, prompt operator / inform client about exemplar capability
    response_data = rating.to_dict()
    if stars == 5:
        response_data["exemplar_eligible"] = True
        response_data["publish_hint"] = (
            f"Report rated 5 stars! You can publish a sanitized reference exemplar to shared agent memory using "
            f"POST /api/v1/findings/{finding.id}/publish-exemplar"
        )

    return jsonify(response_data), 201


@api_bp.get("/findings/<int:fid>/ratings")
@api_key_required
def list_finding_ratings(fid):
    finding = Finding.query.get_or_404(fid)
    return jsonify({
        "finding_id": fid,
        "ratings": [r.to_dict() for r in finding.ratings],
        "average_stars": (
            round(sum(r.stars for r in finding.ratings) / len(finding.ratings), 2)
            if finding.ratings else None
        ),
    })


@api_bp.get("/reports/ratings")
@api_key_required
def list_all_report_ratings():
    """List rated reports with filtering by ranking ('top' | 'bottom'), bug_class, or platform."""
    ranking = request.args.get("ranking", "top").lower()
    bug_class = request.args.get("bug_class")
    platform = request.args.get("platform")
    limit = min(int(request.args.get("limit", 10)), 50)

    query = (
        db.session.query(ReportRating, Finding)
        .join(Finding, ReportRating.finding_id == Finding.id)
    )

    if bug_class:
        query = query.filter(
            (Finding.field.ilike(f"%{bug_class}%")) |
            (Finding.title.ilike(f"%{bug_class}%"))
        )
    if platform and platform != "all":
        query = query.filter(Finding.platform.ilike(f"%{platform}%"))

    if ranking == "top":
        query = query.filter(ReportRating.stars >= 4).order_by(ReportRating.stars.desc(), ReportRating.created_at.desc())
    elif ranking == "bottom":
        query = query.filter(ReportRating.stars <= 2).order_by(ReportRating.stars.asc(), ReportRating.created_at.desc())
    else:
        query = query.order_by(ReportRating.created_at.desc())

    items = query.limit(limit).all()

    result = []
    for r, f in items:
        entry = r.to_dict()
        entry["finding_title"] = f.title
        entry["finding_field"] = f.field
        entry["finding_platform"] = f.platform
        entry["report_path"] = f.report_path
        result.append(entry)

    return jsonify({"total": len(result), "ranking": ranking, "items": result})


@api_bp.get("/reports/guidance")
@api_key_required
def get_report_guidance():
    """Returns statistical analysis and guidance aggregated from historical ratings."""
    bug_class = request.args.get("bug_class")
    platform = request.args.get("platform")
    analysis = report_intelligence.analyze_report_feedback(bug_class=bug_class, platform=platform)
    return jsonify(analysis)


@api_bp.get("/reports/exemplars/<int:fid>")
@api_key_required
def get_report_exemplar(fid):
    """Retrieve full report content and ratings for an exemplar finding."""
    finding = Finding.query.get_or_404(fid)
    from ..workspaces import read_report_content
    content, error = read_report_content(finding.program, finding.report_path) if finding.report_path else ("", "No report path")
    return jsonify({
        "finding_id": finding.id,
        "title": finding.title,
        "platform": finding.platform,
        "field": finding.field,
        "report_path": finding.report_path,
        "report_content": content,
        "report_error": error,
        "ratings": [r.to_dict() for r in finding.ratings],
        "average_stars": (
            round(sum(r.stars for r in finding.ratings) / len(finding.ratings), 2)
            if finding.ratings else None
        ),
    })


@api_bp.post("/findings/<int:fid>/publish-exemplar")
@api_key_required
def publish_finding_exemplar(fid):
    """Operator approval endpoint: sanitizes a 5-star report into a reference exemplar
    and publishes it to .opencode/agent-memory/report-writer/."""
    success, err, data = report_intelligence.publish_finding_as_memory_exemplar(fid)
    if not success:
        return jsonify({"error": err}), 400
    return jsonify({"published": True, "details": data})



@api_bp.post("/artifacts")
@api_key_required
def upload_artifact():
    data = request.get_json(force=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "request body must be an object"}), 400
    if not isinstance(data.get("metadata", {}), dict):
        return jsonify({"error": "metadata must be an object"}), 400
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
        sha256=hashlib.sha256(content).hexdigest(),
        structured_metadata=data.get("metadata", {}),
        **links,
    )
    _save(artifact)
    return jsonify(artifact.to_dict()), 201


@api_bp.get("/enums")
@api_key_required
def get_enums():
    from ..models import EVALUATION_DECISIONS, EVALUATION_PHASES, EVALUATION_REJECTION_REASONS

    return jsonify(
        {
            "severities": SEVERITIES,
            "statuses": STATUSES,
            "evaluation_phases": EVALUATION_PHASES,
            "evaluation_decisions": EVALUATION_DECISIONS,
            "evaluation_rejection_reasons": EVALUATION_REJECTION_REASONS,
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
    stats = Program.stats_for_programs([program.id for program in programs])
    return jsonify([program.to_dict(stats=stats[program.id]) for program in programs])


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
    from ..workspaces import choose_workspace_slug, ensure_handwritten_files, ensure_program_workspace, program_workspace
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
        self_registration_allowed=bool(data.get("self_registration_allowed", False)),
        notes=data.get("notes", ""),
        field=data.get("field", "web"),
        summary=data.get("summary", ""),
        auto_brief=data.get("auto_brief", ""),
        tech_stack=data.get("tech_stack", ""),
        active=data.get("active", True),
    )
    _save(program)
    ensure_program_workspace(program)
    ensure_handwritten_files(program, program_workspace(program))
    return jsonify(program.to_dict()), 201


@api_bp.patch("/programs/<int:pid>")
@api_key_required
def update_program(pid):
    program = Program.query.get_or_404(pid)
    data = request.get_json(force=True) or {}
    if "workspace_slug" in data:
        return jsonify({"error": "workspace_slug is immutable"}), 400
    _apply_fields(program, data, [
        "name", "platform", "program_url", "scope_in", "scope_out",
        "field", "summary", "auto_brief", "tech_stack", "notes",
    ])
    if "logo_url" in data:
        program.logo_url = data.get("logo_url")
    if "active" in data:
        program.active = bool(data["active"])
    if "self_registration_allowed" in data:
        program.self_registration_allowed = bool(data["self_registration_allowed"])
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


@api_bp.post("/programs/<int:pid>/workspace/sync")
@api_key_required
def sync_workspace(pid):
    program = Program.query.get_or_404(pid)
    from ..workspaces import sync_program_workspace

    return jsonify(sync_program_workspace(program))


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
# Populated by .opencode/skills/bb-huge/scripts/bb-import-har.py after someone logs in
# via a real browser (browsermcp) and exports a HAR. Any other agent calls
# GET .../sessions/active to get ready-to-use cookies/headers instead of
# handling login/MFA/CSRF itself. One row per (program_id, label) — saving
# again with the same label upserts in place. See
# .opencode/skills/bb-huge/references/bb-multiagent-orchestration.md for the SOP.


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
    if "browser_profile" in data:
        session_row.browser_profile_encrypted = _json_text(data.get("browser_profile"))
    session_row.status = "active"
    session_row.captured_by = data.get("captured_by")
    session_row.source = data.get("source", "browser_capture")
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
    if "browser_profile" in data:
        session_row.browser_profile_encrypted = _json_text(data["browser_profile"])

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
# The layer that lets a hunter self-register instead of stopping to ask the
# operator for an account. `provision` mints a disposable inbox (app/services/mailclient.py);
# self-registration must be enabled for the program. The hunter then drives
# the target's signup via browser/curl, reads the OTP/magic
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
    Gated because creating target accounts can violate program policy."""
    program = Program.query.get_or_404(pid)
    if not program.self_registration_allowed:
        return jsonify({
            "error": "self-registration is disabled for this program. Get operator "
                     "approval and enable it before provisioning target accounts.",
            "gate": "self_registration_allowed",
        }), 403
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
    from ..services.vuln_eval import (EVALUATOR_VERSION, RULESET_VERSION, EvaluationV2Error,
                             _check_versions, _policy_hash, digest)
    try:
        _check_versions(data)
    except EvaluationV2Error as exc:
        return _v2_failure(exc)

    prev = ReportDraft.query.filter_by(finding_id=fid).order_by(ReportDraft.version.desc()).first()
    next_ver = (prev.version + 1) if prev else 1

    canonical = data.get("canonical") if isinstance(data.get("canonical"), dict) else {
        "title": data.get("title", finding.title),
        "vulnerability_class": data.get("vulnerability_class") or finding.cwe,
        "cwe": data.get("cwe") or finding.cwe,
        "canonical_asset": data.get("canonical_asset") or finding.target,
        "feature_context": data.get("feature_context") or data.get("description", ""),
        "endpoint_location": data.get("endpoint_location"),
        "method_trigger": data.get("method_trigger"),
        "attacker_model": data.get("attacker_model"),
        "prerequisites": data.get("prerequisites") or [],
        "reproduction_steps": data.get("reproduction_steps") or [],
        "expected_behavior": data.get("expected_behavior"),
        "actual_behavior": data.get("actual_behavior"),
        "technical_impact": data.get("technical_impact") or data.get("impact", ""),
        "business_impact": data.get("business_impact"),
        "severity": data.get("severity") or {"label": finding.severity, "score": finding.cvss},
        "evidence_refs": data.get("evidence_refs") or [],
        "test_run_refs": data.get("test_run_refs") or [],
        "remediation": data.get("remediation"),
    }
    canonical.setdefault("cwe", data.get("cwe") or finding.cwe)
    canonical.update({
        "finding_id": fid, "program_id": finding.program_id, "draft_version": next_ver,
        "ruleset_version": RULESET_VERSION, "evaluator_version": EVALUATOR_VERSION,
        "policy_snapshot_hash": _policy_hash(finding),
        "evidence_snapshot_hash": digest([run.record_hash for run in finding.test_runs]),
    })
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
        canonical=canonical,
        content_hash=digest(canonical),
        ruleset_version=RULESET_VERSION,
        evaluator_version=EVALUATOR_VERSION,
        evidence_snapshot_hash=digest([run.record_hash for run in finding.test_runs]),
        policy_snapshot_hash=_policy_hash(finding),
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
    from ..pipelines.recon.tips import generate_tips
    from ..workspaces import ensure_program_workspace

    program = Program.query.get_or_404(pid)
    context = TargetContext.query.filter_by(program_id=pid).first()
    policy = (context.data or {}).get("policy") if context else None
    recon_dir = ensure_program_workspace(program) / "recon"
    recommended_next_actions = generate_tips(recon_dir, policy)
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
            "recommended_next_actions": recommended_next_actions,
            "identities": [
                i.to_dict()
                for i in Identity.query.filter_by(program_id=pid).order_by(Identity.label).all()
            ],
        }
    )


def _pipeline_job(pid, run_id):
    return PipelineJob.query.filter_by(program_id=pid, run_id=run_id, resumable=True).first_or_404()


def _pipeline_state_path(program, run_id):
    from ..workspaces import ensure_program_workspace
    workspace = ensure_program_workspace(program)
    current = workspace / "pipelines" / ".state" / f"{run_id}.json"
    return current if current.is_file() else workspace / "recon" / ".pipeline" / f"{run_id}.json"


def _start_pipeline_thread(job, state_path):
    """Queue the run; the scan worker (separate process, low priority) executes it. Never runs a pipeline in the web process."""
    from ..pipelines.queue import enqueue_job
    enqueue_job(job)


@api_bp.get("/programs/<int:pid>/recon/dossier")
@api_key_required
def recon_dossier(pid):
    """Compact per-host recon record (live, server, tech, IP/CDN, ports, flags, screenshot)."""
    from ..pipelines.recon import dossier
    from ..workspaces import ensure_program_workspace

    program = Program.query.get_or_404(pid)
    rows = dossier.build(ensure_program_workspace(program))
    if request.args.get("live") in {"1", "true"}:
        rows = [row for row in rows if row["live"]]
    if flag := request.args.get("flag"):
        rows = [row for row in rows if any(item.startswith(flag) for item in row["flags"])]
    return jsonify({"count": len(rows), "hosts": rows})


@api_bp.post("/programs/<int:pid>/recon/pipeline/start")
@api_bp.post("/programs/<int:pid>/pipelines/start")
@api_key_required
def start_pipeline(pid):
    from ..pipelines.background import prepare_pipeline_jobs
    from ..pipelines.control import control_job

    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"error": "request body must be an object"}), 400
    program = Program.query.get_or_404(pid)
    try:
        prepared = prepare_pipeline_jobs(program, "api", payload.get("workflow"))
    except (ValueError, RuntimeError) as exc:
        return jsonify({"error": str(exc)}), 400
    for job, _, _, _ in prepared:
        control_job(job, "run", actor="api")  # queues new runs and continues parked ones
    runs = [{"created": created, "run_id": state["run_id"], "state_seq": state["state_seq"], "state": state} for _, _, state, created in prepared]
    response = {"runs": runs, **runs[0]}
    return jsonify(response), 202 if any(run["created"] for run in runs) else 200


def _control_response(pid, run_id, action, stage=None):
    """One control path for REST and MCP: the state file and the job row change together (pipelines.control)."""
    from ..pipelines import load_state
    from ..pipelines.control import control_job

    program = Program.query.get_or_404(pid)
    job = _pipeline_job(pid, run_id)
    state_path = _pipeline_state_path(program, run_id)
    if not state_path.is_file() and action not in {"kill", "pause", "stop"}:
        return jsonify({"error": "pipeline state file is missing"}), 409
    try:
        result = control_job(job, action, stage=stage, actor="api")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if result["errors"] or (not result["changed"] and result["skipped"]):
        return jsonify({"error": "; ".join(result["errors"] + result["skipped"]), **result}), 409
    state = load_state(state_path) if state_path.is_file() else {}
    return jsonify({"run_id": run_id, "state_seq": state.get("state_seq"), "state": state, **result}), 202


@api_bp.post("/programs/<int:pid>/recon/pipeline/<run_id>/resume")
@api_bp.post("/programs/<int:pid>/pipelines/<run_id>/resume")
@api_key_required
def resume_pipeline(pid, run_id):
    return _control_response(pid, run_id, "resume")


@api_bp.post("/programs/<int:pid>/recon/pipeline/<run_id>/pause")
@api_bp.post("/programs/<int:pid>/pipelines/<run_id>/stop")
@api_key_required
def stop_pipeline(pid, run_id):
    return _control_response(pid, run_id, "pause")


@api_bp.post("/programs/<int:pid>/pipelines/<run_id>/<action>")
@api_key_required
def control_pipeline(pid, run_id, action):
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"error": "request body must be an object"}), 400
    if action not in {"run", "skip", "stop", "pause", "kill", "resume"}:
        return jsonify({"error": "invalid pipeline action"}), 400
    return _control_response(pid, run_id, action, payload.get("stage"))


@api_bp.post("/programs/<int:pid>/pipelines/control_all/<action>")
@api_key_required
def control_all_pipelines(pid, action):
    """run-all / pause-all / kill-all / resume-all for a program (queued runs included)."""
    from ..pipelines.control import control_program

    program = Program.query.get_or_404(pid)
    try:
        return jsonify(control_program(program, action, actor="api")), 202
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@api_bp.get("/programs/<int:pid>/recon/pipeline/<run_id>")
@api_bp.get("/programs/<int:pid>/pipelines/<run_id>")
@api_key_required
def get_pipeline(pid, run_id):
    from ..pipelines import load_state
    program = Program.query.get_or_404(pid)
    _pipeline_job(pid, run_id)
    state_path = _pipeline_state_path(program, run_id)
    if not state_path.is_file():
        return jsonify({"error": "pipeline state file is missing"}), 404
    return jsonify(load_state(state_path))


@api_bp.post("/programs/<int:pid>/recon/pipeline/<run_id>/sync")
@api_bp.post("/programs/<int:pid>/pipelines/<run_id>/sync")
@api_key_required
def sync_pipeline_run(pid, run_id):
    from ..pipelines.recon.sync import sync_pipeline
    program = Program.query.get_or_404(pid)
    _pipeline_job(pid, run_id)
    state_path = _pipeline_state_path(program, run_id)
    if not state_path.is_file():
        return jsonify({"error": "pipeline state file is missing"}), 404
    direction = (request.get_json(silent=True) or {}).get("direction", "both")
    try:
        return jsonify(sync_pipeline(program, state_path, direction))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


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
    (app/pipelines/recon/automatic_scripts.py) — same dedup/creation logic either way."""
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


@api_bp.post("/programs/<int:pid>/recon/cve-lookup")
@api_key_required
def recon_cve_lookup(pid):
    """On-demand NVD CVE lookup for a fingerprinted tech+version — a manual
    tool for the recon agent to call, not an automatic background scan."""
    _require_program(pid)
    data = request.get_json(force=True) or {}
    tech = (data.get("tech") or "").strip()
    version = (data.get("version") or "").strip()

    recon_id = data.get("recon_entry_id")
    if recon_id:
        entry = ReconEntry.query.filter_by(id=recon_id, program_id=pid).first()
        if not entry:
            return jsonify({"error": "recon entry not found"}), 404
        tech = tech or entry.value

    if not tech:
        return jsonify({"error": "tech or recon_entry_id is required"}), 400

    cves = cve_lookup.lookup_cves(tech, version)
    return jsonify({"tech": tech, "version": version, "cves": cves})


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
    if status and status not in OBSERVATION_STATUSES:
        return jsonify({"error": f"status must be one of {OBSERVATION_STATUSES}"}), 400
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

    key = data.get("idempotency_key", request.headers.get("Idempotency-Key"))
    if key is not None and (not isinstance(key, str) or not key.strip() or len(key) > 128):
        return jsonify({"error": "idempotency_key must be a nonempty string up to 128 characters"}), 400
    fingerprint = hashlib.sha256(json.dumps(
        {k: v for k, v in data.items() if k != "idempotency_key"},
        sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest() if key else None

    def replay(existing):
        if existing.request_fingerprint != fingerprint:
            return jsonify({"error": "idempotency_key already used with a different payload"}), 409
        _refresh_program_workspace(pid)
        response = jsonify(existing.to_dict())
        response.headers["Idempotency-Replayed"] = "true"
        return response

    if key:
        existing = Observation.query.filter_by(program_id=pid, idempotency_key=key).first()
        if existing:
            return replay(existing)

    observation = Observation(
        idempotency_key=key,
        request_fingerprint=fingerprint,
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
    from sqlalchemy.exc import IntegrityError
    try:
        _save(observation)
    except IntegrityError:
        db.session.rollback()
        existing = Observation.query.filter_by(program_id=pid, idempotency_key=key).first() if key else None
        if existing is None:
            raise
        return replay(existing)
    _refresh_program_workspace(pid)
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

    # Preserve why a surface was ruled out so later sessions do not repeat it.
    if observation.status == "closed" and not (observation.rationale or "").strip():
        return jsonify(
            {"error": "closing an observation requires a rationale (why it's a dead end)"}
        ), 400

    _touch(observation)
    _save()
    _refresh_program_workspace(observation.program_id)
    return jsonify(observation.to_dict())


@api_bp.delete("/observations/<int:oid>")
@api_key_required
def delete_observation(oid):
    observation = Observation.query.get_or_404(oid)
    program_id = observation.program_id
    db.session.delete(observation)
    _save()
    _refresh_program_workspace(program_id)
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
    _refresh_program_workspace(hypothesis.program_id)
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

    err = _surface_link_problem(pid, data.get("asset_id"), data.get("endpoint_id"))
    if err:
        return err

    hypothesis = Hypothesis(
        program_id=pid,
        observation_id=observation_id or None,
        asset_id=data.get("asset_id") or None,
        endpoint_id=data.get("endpoint_id") or None,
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
    _refresh_program_workspace(pid)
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

    if "report_path" in data:
        report_path = data["report_path"]
        if report_path:
            err = _validate_report_path(hypothesis.program, report_path)
            if err:
                return err
            hypothesis.report_path = report_path
        else:
            hypothesis.report_path = None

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

    if "asset_id" in data or "endpoint_id" in data:
        asset_id = data.get("asset_id", hypothesis.asset_id)
        endpoint_id = data.get("endpoint_id", hypothesis.endpoint_id)
        err = _surface_link_problem(hypothesis.program_id, asset_id, endpoint_id)
        if err:
            return err
        hypothesis.asset_id = asset_id or None
        hypothesis.endpoint_id = endpoint_id or None

    _touch(hypothesis)
    _save()
    _refresh_program_workspace(hypothesis.program_id)
    return jsonify(hypothesis.to_dict())


@api_bp.delete("/hypotheses/<int:hid>")
@api_key_required
def delete_hypothesis(hid):
    hypothesis = Hypothesis.query.get_or_404(hid)
    program_id = hypothesis.program_id
    db.session.delete(hypothesis)
    _save()
    _refresh_program_workspace(program_id)
    return jsonify({"deleted": hid})


@api_bp.post("/hypotheses/<int:hid>/promote")
@api_key_required
def promote_hypothesis(hid):
    from ..services.evaluation import hypothesis_promotion_problem

    hypothesis = Hypothesis.query.get_or_404(hid)
    data = request.get_json(force=True) or {}

    problem = hypothesis_promotion_problem(hypothesis)
    if problem:
        return jsonify(problem), 409

    title = (data.get("title") or hypothesis.title).strip()
    if not title:
        return jsonify({"error": "title is required"}), 400

    severity = data.get("severity") or hypothesis.severity_hint or "medium"
    err = _validate_from_data(severity, "severity", SEVERITIES)
    if err:
        return err

    status = "debugging"

    confidence = data.get("confidence", "high")
    err = _validate_from_data(confidence, "confidence", CONFIDENCE_LEVELS)
    if err:
        return err

    # description/poc are legacy columns; the workspace report file is the source
    # of truth now, so stray description/poc in the body are ignored.
    report_path = data.get("report_path") or hypothesis.report_path
    if not report_path:
        return jsonify({"error": {
            "code": "REPORT_PATH_REQUIRED",
            "message": "Promoting a hypothesis requires a report_path pointing at the written workspace file.",
            "fix": "Set it via bb_update_hypothesis(report_path=...) or pass report_path directly.",
        }}), 400
    err = _validate_report_path(hypothesis.program, report_path)
    if err:
        return err

    finding = Finding(
        program_id=hypothesis.program_id,
        hypothesis_id=hypothesis.id,
        asset_id=hypothesis.asset_id,
        endpoint_id=hypothesis.endpoint_id,
        title=title,
        target=(data.get("target") or _derive_target_from_hypothesis(hypothesis)).strip(),
        platform=data.get("platform", hypothesis.program.platform),
        field=data.get("field", "web"),
        severity=severity,
        status="discovered",
        agent=data.get("agent", hypothesis.agent),
        cwe=data.get("cwe") or hypothesis.cwe,
        cvss=_parse_float(data.get("cvss")),
        confidence=confidence,
        report_path=report_path,
        victory_message=data.get("victory_message", ""),
    )
    hypothesis.status = "promoted"
    _touch(hypothesis)

    db.session.add(finding)
    db.session.flush()
    from ..services.vuln_eval import apply_legacy_status
    apply_legacy_status(finding, status, data.get("agent", hypothesis.agent), "api", commit=False)

    _save()
    from ..utils import notify_finding_created
    notify_finding_created(finding)
    _check_alert_rules("finding.created", {
        "title": finding.title,
        "severity": finding.severity,
        "status": finding.status,
        "target": finding.target,
        "finding_id": finding.id,
    }, finding.program_id)
    _refresh_program_workspace(finding.program_id)
    return jsonify({"hypothesis": hypothesis.to_dict(), "finding": finding.to_dict()}), 201


# ── Vulnerability evaluations ───────────────────────────────────────────────


@api_bp.post("/evaluations/run")
@api_key_required
def create_evaluation():
    from ..services.evaluation import EvaluationError, evaluation_is_stale, run_evaluation

    data = request.get_json(force=True) or {}
    try:
        evaluation = run_evaluation(data)
    except EvaluationError as exc:
        status = 404 if exc.code == "SUBJECT_NOT_FOUND" else 400
        return jsonify({"error": {"code": exc.code, "message": str(exc), "transient": False}}), status
    if evaluation.program_id:
        _refresh_program_workspace(evaluation.program_id)
    return jsonify(evaluation.to_dict(evaluation_is_stale(evaluation))), 201


@api_bp.get("/evaluations")
@api_key_required
def list_evaluations():
    from ..services.evaluation import evaluation_is_stale

    query = VulnerabilityEvaluation.query
    filters = {
        "program_id": request.args.get("program_id", type=int),
        "observation_id": request.args.get("observation_id", type=int),
        "hypothesis_id": request.args.get("hypothesis_id", type=int),
        "finding_id": request.args.get("finding_id", type=int),
        "report_draft_id": request.args.get("report_draft_id", type=int),
        "phase": request.args.get("phase", "").strip(),
        "decision": request.args.get("decision", "").strip(),
    }
    for field, value in filters.items():
        if value not in (None, ""):
            query = query.filter(getattr(VulnerabilityEvaluation, field) == value)
    rows = query.order_by(VulnerabilityEvaluation.created_at.desc(), VulnerabilityEvaluation.id.desc()).limit(_limit_arg()).all()
    if request.args.get("latest") in {"1", "true", "yes"}:
        rows = rows[:1]
    return jsonify({"count": len(rows), "evaluations": [row.to_dict(evaluation_is_stale(row)) for row in rows]})


@api_bp.get("/evaluations/<int:evaluation_id>")
@api_key_required
def get_evaluation(evaluation_id):
    from ..services.evaluation import evaluation_is_stale

    evaluation = VulnerabilityEvaluation.query.get_or_404(evaluation_id)
    return jsonify(evaluation.to_dict(evaluation_is_stale(evaluation)))


def _v2_failure(exc):
    return jsonify({"error": {"code": exc.code, "message": str(exc),
                              "details": exc.details, "transient": False}}), 409


@api_bp.get("/evaluation/manifest")
@api_key_required
def get_evaluation_manifest():
    from ..services.vuln_eval import capability_manifest
    return jsonify(capability_manifest())


@api_bp.post("/findings/<int:fid>/test-runs")
@api_key_required
def create_test_run(fid):
    from ..services.vuln_eval import EvaluationV2Error, record_test_run
    finding = Finding.query.get_or_404(fid)
    try:
        row = record_test_run(finding, request.get_json(force=True) or {})
    except EvaluationV2Error as exc:
        return _v2_failure(exc)
    _refresh_program_workspace(finding.program_id)
    return jsonify(row.to_dict()), 201


@api_bp.get("/findings/<int:fid>/test-runs")
@api_key_required
def list_test_runs(fid):
    Finding.query.get_or_404(fid)
    rows = EvaluationTestRun.query.filter_by(finding_id=fid).order_by(EvaluationTestRun.id).all()
    return jsonify({"test_runs": [row.to_dict() for row in rows]})


@api_bp.post("/findings/<int:fid>/evaluate")
@api_key_required
def evaluate_finding_v2(fid):
    from ..services.vuln_eval import EvaluationV2Error, evaluate
    data = request.get_json(force=True) or {}
    finding = Finding.query.get_or_404(fid)
    try:
        row = evaluate(finding, data, data.get("actor") or "manual", data.get("origin") or "api")
    except EvaluationV2Error as exc:
        return _v2_failure(exc)
    _refresh_program_workspace(finding.program_id)
    return jsonify(row.to_dict(False)), 201


@api_bp.post("/findings/<int:fid>/transition")
@api_key_required
def transition_finding_v2(fid):
    from ..services.vuln_eval import EvaluationV2Error, transition
    data = request.get_json(force=True) or {}
    to_state = str(data.get("to_state") or "").upper()
    if to_state not in {"SUBMITTED", "UNDER_REVIEW"}:
        return jsonify({"error": {"code": "SPECIALIZED_TRANSITION_REQUIRED",
                                  "message": "Decision, remediation, retest, reopen, and resolution states are applied only by their authoritative service."}}), 409
    evaluation = VulnerabilityEvaluation.query.get(data.get("evaluation_id")) if data.get("evaluation_id") else None
    finding = Finding.query.get_or_404(fid)
    try:
        row = transition(finding, to_state,
                         data.get("reason_code") or "OPERATOR_TRANSITION",
                         data.get("actor") or "manual", data.get("origin") or "api", evaluation)
    except EvaluationV2Error as exc:
        return _v2_failure(exc)
    _refresh_program_workspace(finding.program_id)
    return jsonify(row.to_dict()), 201


@api_bp.get("/findings/<int:fid>/activity")
@api_key_required
def finding_activity(fid):
    Finding.query.get_or_404(fid)
    rows = VulnerabilityLifecycleEvent.query.filter_by(finding_id=fid).order_by(
        VulnerabilityLifecycleEvent.id).all()
    return jsonify({"events": [row.to_dict() for row in rows]})


@api_bp.post("/findings/<int:fid>/platform-outcome")
@api_key_required
def add_platform_outcome(fid):
    from ..services.vuln_eval import EvaluationV2Error, record_platform_outcome
    finding = Finding.query.get_or_404(fid)
    try:
        row = record_platform_outcome(finding, request.get_json(force=True) or {})
    except EvaluationV2Error as exc:
        return _v2_failure(exc)
    _refresh_program_workspace(finding.program_id)
    return jsonify(row.to_dict()), 201


@api_bp.post("/findings/<int:fid>/remediations")
@api_key_required
def add_remediation(fid):
    from ..services.vuln_eval import EvaluationV2Error, create_remediation
    finding = Finding.query.get_or_404(fid)
    try:
        row = create_remediation(finding, request.get_json(force=True) or {})
    except EvaluationV2Error as exc:
        return _v2_failure(exc)
    _refresh_program_workspace(finding.program_id)
    return jsonify(row.to_dict()), 201


@api_bp.post("/findings/<int:fid>/retests")
@api_key_required
def add_retest(fid):
    from ..services.vuln_eval import EvaluationV2Error, create_retest
    finding = Finding.query.get_or_404(fid)
    try:
        row = create_retest(finding, request.get_json(force=True) or {})
    except EvaluationV2Error as exc:
        return _v2_failure(exc)
    _refresh_program_workspace(finding.program_id)
    return jsonify(row.to_dict()), 201


@api_bp.get("/programs/<int:pid>/executive-report")
@api_key_required
def get_executive_report(pid):
    from ..services.vuln_eval import executive_report
    _require_program(pid)
    return jsonify(executive_report(pid))


# ── Work queue (multi-agent orchestration) ────────────────────────────────────
#
# Generic claim mechanism over the three pipeline stages so a coordinator
# session can dispatch specialist subagents (recon/validate/report) without
# two dispatches grabbing the same item. See
# .opencode/skills/bb-huge/references/bb-multiagent-orchestration.md for the SOP.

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
    # tier so the next interactive session starts with the best signal.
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
        renewed = (
            db.session.query(model)
            .filter(model.id == data["id"], model.claimed_by == data["claimed_by"])
            .update({"claimed_at": datetime.now(timezone.utc)})
        )
        db.session.commit()
        if not renewed:
            item = model.query.get_or_404(data["id"])
            return jsonify({"error": "already claimed", "claimed_by": item.claimed_by}), 409
        item = model.query.get(data["id"])
        return jsonify({"kind": kind, "item": item.to_dict(), "outcome": "renewed"})

    item = model.query.get(data["id"])
    return jsonify({"kind": kind, "item": item.to_dict(), "outcome": "claimed"})


@api_bp.post("/work-queue/release")
@api_key_required
def work_queue_release():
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
        .filter(model.id == data["id"], model.claimed_by == data["claimed_by"])
        .update({"claimed_by": None, "claimed_at": None})
    )
    db.session.commit()
    if not updated:
        item = model.query.get_or_404(data["id"])
        return jsonify({"error": "claim owned by another worker", "claimed_by": item.claimed_by}), 409
    item = model.query.get(data["id"])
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
    """Batch-create multiple assets under a program.

    Accepts `assets` (list of asset objects) or `text` (a plain host-per-line
    block, '#' comments allowed — same shape as assets.generated.txt/Scope.txt,
    for pasting a scope-like list straight in; kind is inferred).
    """
    _require_program(pid)
    data = request.get_json(force=True) or {}
    assets_data = list(data.get("assets") or [])
    text = data.get("text") or ""
    if text:
        from ..pipelines.checkpoint import _normalize_host

        for line in text.splitlines():
            token = line.strip()
            if not token or token.startswith("#"):
                continue
            host = _normalize_host(token)
            if host and "." in host:
                assets_data.append({"identifier": host, "kind": "subdomain" if host.count(".") > 1 else "domain"})
    if not assets_data or not isinstance(assets_data, list):
        return jsonify({"error": "assets list or text is required"}), 400

    created, errors, skipped, updated = _import_assets(pid, assets_data)

    return jsonify({
        "created": [asset.to_dict() for asset in created],
        "errors": errors,
        "total_created": len(created),
        "total_updated": updated,
        "total_skipped_duplicates": skipped,
        "total_errors": len(errors),
    }), 201 if created else 200


def _import_assets(program_id, assets_data):
    """Shared idempotent asset import used by API, quick recon, and pipelines."""
    existing = {
        asset.identifier: asset for asset in Asset.query.filter_by(program_id=program_id).all()
    }
    created = []
    errors = []
    skipped = 0
    updated = 0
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

        asset = existing.get(identifier)
        if asset is not None:
            changed = False
            for field, value in {
                "live": asset_data.get("live"),
                "last_status_code": asset_data.get("status_code"),
                "last_title": asset_data.get("title"),
                "last_seen_at": _parse_datetime(asset_data.get("last_seen_at") or asset_data.get("checked_at")),
            }.items():
                if value is not None and getattr(asset, field) != value:
                    setattr(asset, field, value)
                    changed = True
            if "technologies" in asset_data or "tech" in asset_data:
                technologies = sorted(set(asset_data.get("technologies") or asset_data.get("tech") or []))
                serialized = json.dumps(technologies)
                if asset.technologies_json != serialized:
                    asset.technologies_json = serialized
                    changed = True
            if asset_data.get("probe"):
                probe = json.dumps(asset_data["probe"], sort_keys=True, separators=(",", ":"))
                if asset.probe_json != probe:
                    asset.probe_json = probe
                    changed = True
            if asset_data.get("live") and asset.first_live_at is None:
                asset.first_live_at = _parse_datetime(asset_data.get("last_seen_at") or asset_data.get("checked_at")) or datetime.utcnow()
                changed = True
            if changed:
                _touch(asset)
                updated += 1
            else:
                skipped += 1
            continue

        asset = Asset(
            program_id=program_id,
            kind=kind,
            identifier=identifier,
            environment=environment,
            notes=asset_data.get("notes", ""),
            active=asset_data.get("active", True),
            live=asset_data.get("live"),
            last_status_code=asset_data.get("status_code"),
            last_title=asset_data.get("title"),
            technologies_json=json.dumps(sorted(set(asset_data.get("technologies") or asset_data.get("tech") or []))),
            last_seen_at=_parse_datetime(asset_data.get("last_seen_at") or asset_data.get("checked_at")),
            probe_json=json.dumps(asset_data.get("probe") or {}, sort_keys=True, separators=(",", ":")),
            first_live_at=(_parse_datetime(asset_data.get("last_seen_at") or asset_data.get("checked_at")) or datetime.utcnow()) if asset_data.get("live") else None,
        )
        db.session.add(asset)
        created.append(asset)
        existing[identifier] = asset

    if created:
        _save()

    return created, errors, skipped, updated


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
    (app/pipelines/recon/automatic_scripts.py) — same auto-asset-creation/dedup logic either way.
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

    if created:
        from ..services.endpoint_probe import maybe_probe_endpoints

        db.session.flush()  # resolve endpoint.asset before probing
        maybe_probe_endpoints(created)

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
    db.session.add(endpoint)
    db.session.flush()  # resolve endpoint.asset before probing
    from ..services.endpoint_probe import maybe_probe_endpoint

    maybe_probe_endpoint(endpoint)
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
    Finding.query.get_or_404(fid)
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

    from ..services.vuln_eval import EvaluationV2Error, apply_legacy_status
    updated = []
    for fid in ids:
        finding = db.session.get(Finding, fid)
        if finding:
            resolution_err = _apply_resolution(finding, status, data)
            if resolution_err:
                return resolution_err
            try:
                apply_legacy_status(finding, status, data.get("actor") or "manual", "bulk_api", commit=False)
            except EvaluationV2Error as exc:
                db.session.rollback()
                return jsonify({"error": {"code": exc.code, "message": str(exc), "details": exc.details},
                                "finding_id": fid}), 409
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


# ── Work-queue recovery ───────────────────────────────────────────────────────

@api_bp.post("/work-queue/recover")
@api_key_required
def recover_stale_claims():
    """Release abandoned interactive-session claims after a bounded timeout."""
    minutes = request.args.get("older_than_minutes", default=30, type=int)
    if minutes < 1:
        return jsonify({"error": "older_than_minutes must be at least 1"}), 400
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    counts = {}
    for kind, model in _WORK_QUEUE_MODELS.items():
        rows = model.query.filter(
            model.claimed_by.isnot(None), model.claimed_at < cutoff
        ).all()
        for row in rows:
            row.claimed_by = None
            row.claimed_at = None
        counts[kind] = len(rows)
    db.session.commit()
    return jsonify({
        "outcome": "recovered",
        "released": counts,
        "older_than_minutes": minutes,
    })


# ── Report prepare-submission: snapshot a draft + apply the fail-closed gate ──
# Completes the hunt→report→submit pipeline end. bb-huge NEVER submits externally;
# this snapshots the current finding as a ReportDraft and returns the submit-guard
# decision (save_local | submit | blocked). Actual publishing stays operator+bbsa.
# See app/services/submit_guard.py and documentations/rules/reporting.md.

@api_bp.post("/findings/<int:fid>/prepare-submission")
@api_key_required
def prepare_submission(fid):
    from ..services.submit_guard import decide_submission
    from ..services.vuln_eval import report_readiness

    finding = Finding.query.get_or_404(fid)
    data = request.get_json(silent=True) or {}

    draft = _report_draft(finding, data.get("report_draft_id"))
    if not draft:
        return jsonify({
            "error": {
                "code": "DRAFT_REQUIRED",
                "message": "Submission preparation requires an existing report draft.",
                "fix": f"Create a report draft for finding {fid}, evaluate it, then prepare it.",
                "transient": False,
            },
            "required_decision": "READY_FOR_SUBMISSION",
        }), 409
    current_evaluation, missing = report_readiness(finding, draft)
    if missing:
        return jsonify({"error": {"code": "EVALUATION_REQUIRED",
                                  "message": "Submission requires a current TRIAGED vuln-eval-2 decision for the latest draft.",
                                  "missing_requirements": missing}}), 409

    # 2) platform: explicit override, else the program's platform.
    platform = data.get("platform")
    if not platform:
        program = Program.query.get(finding.program_id) if getattr(finding, "program_id", None) else None
        platform = getattr(program, "platform", None)

    platform_key = (platform or "").lower().replace(" ", "")
    body = draft.canonical
    title = body.get("title") or draft.title or finding.title
    summary = body.get("feature_context") or draft.summary or draft.description
    steps = "\n".join(f"{index}. {step}" for index, step in enumerate(
        body.get("reproduction_steps") or [draft.poc], 1))
    impact = "\n\n".join(filter(None, [body.get("technical_impact"), body.get("business_impact")])) or draft.impact
    if platform_key in {"bugbounty.sa", "bugbountysa"}:
        from html import escape
        report = (
            f"<h1>{escape(title)}</h1><h2>Summary</h2><p>{escape(summary or '')}</p>"
            f"<h2>Steps to reproduce</h2><pre>{escape(steps)}</pre>"
            f"<h2>Impact</h2><p>{escape(impact or '')}</p>"
        )
        extension, content_type = "html", "text/html"
    else:
        report = (
            f"# {title}\n\n## Summary\n\n{summary}\n\n"
            f"## Steps to reproduce\n\n{steps}\n\n"
            f"## Impact\n\n{impact}\n"
        )
        extension, content_type = "md", "text/markdown"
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
    duplicate_data = current_evaluation.result.get("submission", {}).get("duplicate_risk", {}) if current_evaluation else {}
    return jsonify({
        "finding_id": fid,
        "platform": platform,
        "draft_version": draft.version,
        "action": action,
        "reason": reason,
        "content_type": content_type,
        "report": report,
        "local_path": local_path,
        "evaluation_id": current_evaluation.id if current_evaluation else None,
        "duplicates": duplicate_data.get("related_finding_ids", []),
    })


# ─── Webhook.site OOB endpoints ──────────────────────────────────────────────


@api_bp.route("/programs/<int:pid>/webhooks", methods=["GET"])
@api_key_required
def list_webhooks(pid):
    _require_program(pid)
    webhooks = ProgramWebhook.query.filter_by(program_id=pid).order_by(ProgramWebhook.created_at.desc()).all()
    return jsonify({"webhooks": [w.to_dict() for w in webhooks]})


@api_bp.route("/programs/<int:pid>/webhooks", methods=["POST"])
@api_key_required
def create_webhook_endpoint(pid):
    _require_program(pid)
    data = request.get_json(force=True) if request.data else {}
    label = str(data.get("label", "")).strip()
    purpose = data.get("purpose", "general")
    created_by = data.get("created_by", "manual")
    invalid = _validate_choice(purpose, ["ssrf", "xss", "xxe", "ssti", "blind_sqli", "canary", "email", "general"], "purpose")
    if invalid:
        return invalid
    invalid = _validate_choice(created_by, AGENTS, "created_by")
    if invalid:
        return invalid
    finding_id = data.get("finding_id")
    if finding_id:
        finding = Finding.query.get_or_404(finding_id)
        invalid = _check_ownership(finding, pid, "finding")
        if invalid:
            return invalid

    from mcp_servers.webhook import WebhookSiteError, create_webhook
    try:
        result = create_webhook(api_key=os.environ.get("WEBHOOK_SITE_API_KEY"))
    except WebhookSiteError as exc:
        return jsonify({"error": str(exc)}), 502

    hook = ProgramWebhook(
        program_id=pid,
        webhook_token=result["token"],
        webhook_url=result["url"],
        email=result["email"],
        dns=result["dns"],
        label=label,
        purpose=purpose,
        finding_id=finding_id,
        created_by=created_by,
    )
    db.session.add(hook)
    _save()
    return jsonify(hook.to_dict()), 201


@api_bp.route("/programs/<int:pid>/webhooks/<int:wid>/callbacks", methods=["GET"])
@api_key_required
def list_webhook_callbacks(pid, wid):
    hook = ProgramWebhook.query.get_or_404(wid)
    invalid = _check_ownership(hook, pid, "webhook")
    if invalid:
        return invalid
    callbacks = WebhookCallback.query.filter_by(webhook_id=wid).order_by(WebhookCallback.created_at.desc()).limit(100).all()
    return jsonify({"callbacks": [c.to_dict() for c in callbacks]})


@api_bp.get("/programs/<int:pid>/webhooks/<int:wid>/callbacks/<int:cid>")
@api_key_required
def get_webhook_callback(pid, wid, cid):
    hook = ProgramWebhook.query.get_or_404(wid)
    invalid = _check_ownership(hook, pid, "webhook")
    if invalid:
        return invalid
    callback = WebhookCallback.query.filter_by(id=cid, webhook_id=wid).first_or_404()
    return jsonify(callback.to_dict(include_raw=True))


@api_bp.route("/programs/<int:pid>/webhooks/<int:wid>/refresh", methods=["POST"])
@api_key_required
def refresh_webhook_callbacks(pid, wid):
    hook = ProgramWebhook.query.get_or_404(wid)
    invalid = _check_ownership(hook, pid, "webhook")
    if invalid:
        return invalid

    from mcp_servers.webhook import WebhookSiteError, get_requests
    try:
        requests_data = get_requests(hook.webhook_token)
    except WebhookSiteError as exc:
        return jsonify({"error": str(exc)}), 502

    new_count = 0
    existing = {c.request_uuid for c in WebhookCallback.query.filter_by(webhook_id=wid).all()}
    for req in requests_data:
        request_uuid = req.get("uuid")
        if not request_uuid or request_uuid in existing:
            continue
        cb_url = req.get("url", "")
        cb = WebhookCallback(
            webhook_id=wid,
            request_uuid=request_uuid,
            callback_type=req.get("type", "http"),
            method=req.get("method"),
            source_ip=req.get("ip"),
            url=cb_url,
            identifier=_extract_id_from_url(cb_url),
            user_agent=_header_text(req.get("headers"), "user-agent"),
            headers_json=json.dumps(req.get("headers", {})),
            body_preview=str(req.get("content", ""))[:262144],
            raw_json=json.dumps(req),
            received_at=_parse_ts(req.get("created_at")),
        )
        db.session.add(cb)
        existing.add(request_uuid)
        new_count += 1

    if new_count:
        hook.callback_count += new_count
        hook.last_callback_at = datetime.now(timezone.utc)
        _save()

    return jsonify({"new_callbacks": new_count, "total": hook.callback_count})


@api_bp.route("/programs/<int:pid>/webhooks/generate", methods=["POST"])
@api_key_required
def generate_oob_payloads(pid):
    _require_program(pid)
    data = request.get_json(force=True) if request.data else {}
    token = data.get("webhook_token")
    kind = data.get("kind", "ssrf")
    identifier = data.get("identifier")

    if not token:
        return jsonify({"error": "webhook_token required"}), 400

    hook = ProgramWebhook.query.filter_by(program_id=pid, webhook_token=token).first()
    if hook is None:
        return jsonify({"error": "webhook does not belong to this program"}), 400
    from mcp_servers.webhook import generate_payloads
    try:
        return jsonify(generate_payloads(token, kind, identifier))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


def _extract_id_from_url(url):
    """Extract ?id= parameter from a webhook URL."""
    try:
        from urllib.parse import urlparse, parse_qs
        return parse_qs(urlparse(url).query).get("id", [None])[0]
    except Exception:
        return None


def _parse_ts(ts_str):
    """Parse ISO timestamp string to datetime."""
    if not ts_str:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
    except Exception:
        return None


@api_bp.get("/programs/<int:pid>/graph")
@api_key_required
def query_recon_graph(pid):
    """Query the fresh, program-scoped hunt graph.

    `mode=neighbors` (default): traverse around `ref` (depth/direction/relation|predicate/kind/limit plus the
    typed filters derivation, min_confidence, as_of, include_invalid, typed_only). `mode=chains`: attack
    chains (from_ref, outcome, host, min_confidence, include_inferred, max_depth, limit, as_of,
    fmt=full|compact, budget_chars). `mode=ontology`: the predicate registry. Any unparseable number,
    timestamp or mode answers HTTP 400 with `{"error": ...}` (it used to be an uncaught ValueError -> 500).
    Validation runs before the (possibly slow) lazy rebuild.
    """
    from ..services import graph_ontology
    from ..services.recon_graph import (chains_from_args, graph_mode, graph_needs_rebuild, neighbor_filters, query_graph,
                                        rebuild_graph)
    _require_program(pid)
    program = Program.query.get_or_404(pid)
    a = request.args
    try:
        mode = graph_mode(a)
        depth, limit = int(a.get("depth", 1)), int(a.get("limit", 200))
        if mode == "ontology":
            return jsonify(graph_ontology.ontology_dict())
        if graph_needs_rebuild(program):
            rebuild_graph(program, merge_shared=False)
        if mode == "chains":
            result = chains_from_args(pid, a)
        else:
            result = query_graph(pid, a.get("ref"), depth, a.get("direction", "out"), a.get("relation"), a.get("kind"),
                                 limit, **neighbor_filters(a))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return (result["text"], 200, {"Content-Type": "text/plain"}) if a.get("format") == "text" and "error" not in result else jsonify(result)


@api_bp.get("/programs/<int:pid>/graph/ontology")
@api_key_required
def graph_ontology_view(pid):
    """The typed predicate registry (domain/range/props/templates), node-kind classes and field classes as JSON."""
    from ..services import graph_ontology
    _require_program(pid)
    return jsonify(graph_ontology.ontology_dict())


@api_bp.post("/programs/<int:pid>/graph/rebuild")
@api_key_required
def rebuild_recon_graph(pid):
    from ..services.recon_graph import rebuild_graph
    return jsonify(rebuild_graph(Program.query.get_or_404(pid)))


@api_bp.post("/programs/<int:pid>/graph/events")
@api_key_required
def create_graph_learning_event(pid):
    from ..services.recon_graph import create_learning_event
    program = Program.query.get_or_404(pid)
    data = request.get_json(force=True, silent=True) or {}
    actor_type = data.get("actor_type", "agent")
    if actor_type not in {"agent", "tool"}:
        return jsonify({"error": "API learning events must identify an agent or tool"}), 400
    try:
        event = create_learning_event(program, data, actor_type)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"event": event.to_dict()}), 201


@api_bp.get("/programs/<int:pid>/graph/learning")
@api_key_required
def graph_learning_context(pid):
    from ..models import HuntLearningEvent
    from sqlalchemy import and_, not_
    _require_program(pid)
    try:
        limit = min(100, max(1, int(request.args.get("limit", 30))))
    except ValueError:
        return jsonify({"error": "limit must be an integer"}), 400
    ledger = HuntLearningEvent.query.filter_by(program_id=pid)
    low_signal_recall = and_(HuntLearningEvent.event_type == "knowledge_recall",
                             HuntLearningEvent.outcome == "inconclusive")
    omitted = ledger.filter(low_signal_recall).count()
    feedback_counts = dict(
        ledger.filter(not_(low_signal_recall))
        .with_entities(HuntLearningEvent.event_type, db.func.count(HuntLearningEvent.id))
        .group_by(HuntLearningEvent.event_type).all()
    )
    event_types = ("action_outcome", "relation_review", "hypothesis_outcome", "skill_recall",
                   "knowledge_recall", "observation_review", "next_action", "learning_feedback")
    buckets = {
        event_type: (ledger.filter_by(event_type=event_type).filter(not_(low_signal_recall))
                     .order_by(HuntLearningEvent.created_at.desc(), HuntLearningEvent.id.desc())
                     .limit(limit).all())
        for event_type in event_types
    }
    events = []
    for index in range(limit):
        for event_type in event_types:
            if index < len(buckets[event_type]) and len(events) < limit:
                events.append(buckets[event_type][index])
    events.sort(key=lambda event: (event.created_at, event.id), reverse=True)
    sampled_counts = {}
    for event in events:
        sampled_counts[event.event_type] = sampled_counts.get(event.event_type, 0) + 1
    omitted_by_type = {event_type: count - sampled_counts.get(event_type, 0)
                       for event_type, count in feedback_counts.items()
                       if count > sampled_counts.get(event_type, 0)}
    return jsonify({"program_id": pid, "events": [event.to_dict() for event in events],
                    "omitted_unrated_knowledge_recalls": omitted,
                    "feedback_counts": feedback_counts,
                    "omitted_feedback_events": sum(omitted_by_type.values()),
                    "omitted_feedback_by_type": omitted_by_type,
                    "selection_policy": "recent feedback sampled across event types; action and review outcomes get priority"})


@api_bp.get("/programs/<int:pid>/graph/source-records")
@api_key_required
def graph_source_records(pid):
    from ..services.recon_graph import read_source_records
    _require_program(pid)
    program = Program.query.get_or_404(pid)
    try:
        offset = int(request.args.get("offset", 0))
        limit = int(request.args.get("limit", 50))
        result = read_source_records(program, request.args.get("path", ""), offset, limit)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@api_bp.get("/programs/<int:pid>/graph/review-queue")
@api_key_required
def graph_review_queue(pid):
    from ..services.recon_graph import graph_needs_rebuild, rebuild_graph, relationship_review_queue
    _require_program(pid)
    program = Program.query.get_or_404(pid)
    if graph_needs_rebuild(program):
        rebuild_graph(program, merge_shared=False)
    try:
        offset = int(request.args.get("offset", 0))
        limit = min(200, int(request.args.get("limit", 100)))
        result = relationship_review_queue(pid, offset, limit)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@api_bp.get("/programs/<int:pid>/graph/unlinked-nodes")
@api_key_required
def graph_unlinked_nodes(pid):
    from ..services.recon_graph import graph_needs_rebuild, rebuild_graph, unlinked_node_queue
    _require_program(pid)
    program = Program.query.get_or_404(pid)
    if graph_needs_rebuild(program):
        rebuild_graph(program, merge_shared=False)
    try:
        offset = int(request.args.get("offset", 0))
        limit = min(200, int(request.args.get("limit", 100)))
        result = unlinked_node_queue(pid, offset, limit)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@api_bp.get("/programs/<int:pid>/graph/contradictions")
@api_key_required
def graph_contradictions(pid):
    from ..services.recon_graph import graph_needs_rebuild, rebuild_graph, relationship_conflict_queue
    _require_program(pid)
    program = Program.query.get_or_404(pid)
    if graph_needs_rebuild(program):
        rebuild_graph(program, merge_shared=False)
    try:
        offset = int(request.args.get("offset", 0))
        limit = min(200, int(request.args.get("limit", 100)))
        result = relationship_conflict_queue(pid, offset, limit)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@api_bp.get("/programs/<int:pid>/target-entities")
@api_key_required
def list_target_entities(pid):
    from ..models import TargetEntity
    _require_program(pid)
    return jsonify({"entities": [item.to_dict() for item in TargetEntity.query.filter_by(program_id=pid).all()]})


@api_bp.get("/programs/<int:pid>/target-relationships")
@api_key_required
def list_target_relationships(pid):
    """List the program's graph relationships, LIVE ones by default.

    Why: since schema v5 a fact whose source vanished is retired as a tombstone (invalid_at/expired_at set)
    instead of deleted, up to 5000 per program. Returning them as ordinary rows made this endpoint report
    chain facts that `bb_graph_query` says no longer hold. `?include_invalid=1` returns the history too
    (each row still carries invalid_at/expired_at so a consumer can tell them apart).
    """
    from ..models import TargetRelationship
    _require_program(pid)
    query = TargetRelationship.query.filter_by(program_id=pid)
    if str(request.args.get("include_invalid", "")).lower() not in {"1", "true", "yes"}:
        query = query.filter(TargetRelationship.invalid_at.is_(None), TargetRelationship.expired_at.is_(None))
    return jsonify({"relationships": [item.to_dict() for item in query.all()]})
