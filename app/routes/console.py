"""The live hunt console — the operator's cockpit.

A session-authed page per program that streams the autonomous worker's activity
(the ordered runtime_events log) over SSE, shows cost/status/pipeline/priority/scope
meters, and drives start/stop. Renders from the same data the agents write (the
event log + the REST API) — no UI-only store. See
documentations/system/14-ux-and-interfaces.md and
documentations/tasks/autonomous-live-upgrade/console-spec.md.
"""

import json
import time
import html
import os
import threading
from collections import defaultdict
from pathlib import Path

import markdown2
from markupsafe import Markup

from flask import Blueprint, Response, current_app, jsonify, render_template, request, stream_with_context

from .. import db
from ..models import AgentSession, Artifact, Asset, CoverageCheck, Endpoint, Finding, Hypothesis, Identity, InboxMessage, Observation, Program, ReportDraft, RuntimeEvent
from .auth import login_required

console_bp = Blueprint("console", __name__)


def _pipeline_counts(pid):
    return {
        "observations": Observation.query.filter_by(program_id=pid).count(),
        "hypotheses": Hypothesis.query.filter_by(program_id=pid).count(),
        "findings": Finding.query.filter_by(program_id=pid).count(),
    }

_STREAM_LIFETIME_S = 300  # client reconnects (with ?after=<last seq>) after this
_POLL_INTERVAL_S = 1.5
_STREAM_COUNTS = defaultdict(int)
_STREAM_LOCK = threading.Lock()


@console_bp.route("/programs/<int:pid>/console")
@login_required
def console(pid):
    program = Program.query.get_or_404(pid)
    session = AgentSession.query.filter_by(program_id=pid).first()
    recent = (
        RuntimeEvent.query.filter_by(program_id=pid)
        .order_by(RuntimeEvent.seq.desc())
        .limit(200)
        .all()
    )
    recent = list(reversed(recent))
    artifacts = (
        Artifact.query.filter_by(program_id=pid)
        .order_by(Artifact.uploaded_at.desc())
        .all()
    )
    priorities = Observation.query.filter_by(program_id=pid, status="open").order_by(
        db.case((Observation.priority == "hot", 0), (Observation.priority == "warm", 1), else_=2),
        Observation.updated_at.desc(),
    ).limit(8).all()
    findings = Finding.query.filter_by(program_id=pid).order_by(Finding.updated_at.desc()).limit(8).all()
    report_finding = next((finding for finding in findings if finding.status == "confirmed"), findings[0] if findings else None)
    draft = ReportDraft.query.filter_by(finding_id=report_finding.id).order_by(ReportDraft.version.desc()).first() if report_finding else None
    report_source = (draft.description if draft else report_finding.description) if report_finding else ""
    coverage = CoverageCheck.query.join(Endpoint).join(Asset).filter(
        Asset.program_id == pid, Asset.active.is_(True), CoverageCheck.required.is_(True)
    ).all()
    coverage_summary = {
        "completed": sum(row.status in {"passed", "failed", "not_applicable"} for row in coverage),
        "required": len(coverage),
        "blocked": sum(row.status == "blocked" for row in coverage),
    }
    workspace = Path(current_app.config["PROGRAMS_ROOT"]) / program.workspace_slug
    goals = {}
    for name in ("long-term-goal.md", "short-term-goals.md"):
        try:
            goals[name] = (workspace / name).read_text(encoding="utf-8")[:4000]
        except OSError:
            goals[name] = ""
    return render_template(
        "console.html",
        program=program,
        session=session.to_dict() if session else None,
        history=[e.to_dict() for e in recent],
        artifacts=artifacts,
        priorities=priorities,
        findings=findings,
        identities=Identity.query.filter_by(program_id=pid).all(),
        approvals=InboxMessage.query.filter_by(program_id=pid, status="pending").order_by(InboxMessage.created_at.desc()).all(),
        programs=Program.query.filter_by(active=True).order_by(Program.name).all(),
        goals=goals,
        report_finding=report_finding,
        report_source=report_source,
        report_html=Markup(markdown2.markdown(html.escape(report_source))),
        coverage_summary=coverage_summary,
        last_seq=(recent[-1].seq if recent else 0),
    )


@console_bp.route("/programs/<int:pid>/stream")
@login_required
def stream(pid):
    from flask import request

    Program.query.get_or_404(pid)
    after = request.args.get("after", default=0, type=int)
    host = request.remote_addr or "unknown"
    limit = max(1, int(os.environ.get("BB_HUGE_MAX_CONSOLE_STREAMS_PER_HOST", "4")))
    with _STREAM_LOCK:
        if _STREAM_COUNTS[host] >= limit:
            return jsonify({"error": f"console stream limit reached ({limit})"}), 429
        _STREAM_COUNTS[host] += 1

    @stream_with_context
    def gen():
        cursor = after
        started = time.time()
        try:
            # nudge proxies to not buffer
            yield ": stream open\n\n"
            while time.time() - started < _STREAM_LIFETIME_S:
                events = (
                    RuntimeEvent.query.filter(
                        RuntimeEvent.program_id == pid, RuntimeEvent.seq > cursor
                    )
                    .order_by(RuntimeEvent.seq.asc())
                    .limit(200)
                    .all()
                )
                for e in events:
                    cursor = e.seq
                    yield f"event: activity\ndata: {json.dumps(e.to_dict())}\n\n"
                session = AgentSession.query.filter_by(program_id=pid).first()
                yield "event: session\ndata: " + json.dumps(
                    {
                        "session": session.to_dict() if session else None,
                        "last_seq": cursor,
                        "counts": _pipeline_counts(pid),
                    }
                ) + "\n\n"
                db.session.remove()  # keep connections short-lived (WAL)
                time.sleep(_POLL_INTERVAL_S)
        finally:
            with _STREAM_LOCK:
                _STREAM_COUNTS[host] = max(0, _STREAM_COUNTS[host] - 1)

    return Response(
        gen(),
        mimetype="text/event-stream",
        # NB: no "Connection" header — it's a hop-by-hop header that waitress
        # rejects under PEP 3333 (WSGI). The server manages keep-alive itself.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@console_bp.route("/programs/<int:pid>/console/start", methods=["POST"])
@login_required
def console_start(pid):
    program = Program.query.get_or_404(pid)
    from .api import spawn_hunt_worker

    # Provider + cost cap live on the program settings page, not the console.
    data = request.get_json(silent=True) or {}
    result = spawn_hunt_worker(
        pid,
        budget_usd=data.get("budget_usd", program.agent_budget_usd),
        backend=data.get("backend") or program.agent_backend,
        prompt=data.get("prompt"),
        base_url=request.host_url,
        dev_key=current_app.config.get("DEV_KEY", ""),
        programs_root=current_app.config.get("PROGRAMS_ROOT", ""),
    )
    status = 409 if result["outcome"] == "already_running" else 429 if result["outcome"] == "refused" else 400 if result["outcome"] == "invalid_backend" else 200
    return jsonify(result), status


@console_bp.route("/programs/<int:pid>/console/stop", methods=["POST"])
@login_required
def console_stop(pid):
    Program.query.get_or_404(pid)
    from .api import terminate_hunt_worker

    return jsonify(terminate_hunt_worker(pid))


@console_bp.route("/programs/<int:pid>/console/reset", methods=["POST"])
@login_required
def console_reset(pid):
    Program.query.get_or_404(pid)
    from .api import reset_hunt
    return reset_hunt.__wrapped__(pid)


@console_bp.post("/programs/<int:pid>/console/report-preview")
@login_required
def console_report_preview(pid):
    Program.query.get_or_404(pid)
    source = ((request.get_json(silent=True) or {}).get("source") or "")[:100000]
    return jsonify({"html": markdown2.markdown(html.escape(source))})


@console_bp.post("/programs/<int:pid>/console/report-save")
@login_required
def console_report_save(pid):
    Program.query.get_or_404(pid)
    data = request.get_json(silent=True) or {}
    finding = Finding.query.filter_by(id=data.get("finding_id"), program_id=pid).first_or_404()
    previous = ReportDraft.query.filter_by(finding_id=finding.id).order_by(ReportDraft.version.desc()).first()
    draft = ReportDraft(
        finding_id=finding.id, version=(previous.version + 1 if previous else 1),
        title=finding.title, description=(data.get("source") or "")[:100000],
        poc=finding.poc, cwe=finding.cwe, cvss=finding.cvss,
    )
    db.session.add(draft)
    db.session.commit()
    return jsonify(draft.to_dict()), 201


@console_bp.post("/programs/<int:pid>/console/report-prepare/<int:fid>")
@login_required
def console_report_prepare(pid, fid):
    Finding.query.filter_by(id=fid, program_id=pid).first_or_404()
    from .api import prepare_submission
    return prepare_submission.__wrapped__(fid)


@console_bp.route("/programs/<int:pid>/console/message", methods=["POST"])
@login_required
def console_message(pid):
    """Record a message and resume an idle session with it as the next prompt."""
    program = Program.query.get_or_404(pid)
    text = (request.get_json(silent=True) or {}).get("text", "").strip()
    if not text:
        return jsonify({"error": "empty message"}), 400
    resumed = False
    from .api import record_operator_message, spawn_hunt_worker, worker_running
    event = record_operator_message(program, text)
    if not worker_running(pid):
        result = spawn_hunt_worker(
            pid,
            prompt=text,
            base_url=request.host_url,
            dev_key=current_app.config.get("DEV_KEY", ""),
            programs_root=current_app.config.get("PROGRAMS_ROOT", ""),
        )
        resumed = result.get("outcome") == "started"
    response = event.to_dict()
    response["resumed"] = resumed
    return jsonify(response), 201
