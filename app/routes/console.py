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

from flask import Blueprint, Response, current_app, jsonify, render_template, request, stream_with_context

from .. import db
from ..models import AgentSession, Artifact, Finding, Hypothesis, Observation, Program, RuntimeEvent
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
    return render_template(
        "console.html",
        program=program,
        session=session.to_dict() if session else None,
        history=[e.to_dict() for e in recent],
        artifacts=artifacts,
        last_seq=(recent[-1].seq if recent else 0),
    )


@console_bp.route("/programs/<int:pid>/stream")
@login_required
def stream(pid):
    from flask import request

    Program.query.get_or_404(pid)
    after = request.args.get("after", default=0, type=int)

    @stream_with_context
    def gen():
        cursor = after
        started = time.time()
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
    Program.query.get_or_404(pid)
    from .api import spawn_hunt_worker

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
    return jsonify(result), (409 if result["outcome"] == "already_running" else 200)


@console_bp.route("/programs/<int:pid>/console/stop", methods=["POST"])
@login_required
def console_stop(pid):
    Program.query.get_or_404(pid)
    from .api import terminate_hunt_worker

    return jsonify(terminate_hunt_worker(pid))


@console_bp.route("/programs/<int:pid>/console/message", methods=["POST"])
@login_required
def console_message(pid):
    """Record a message and resume an idle session with it as the next prompt."""
    program = Program.query.get_or_404(pid)
    text = (request.get_json(silent=True) or {}).get("text", "").strip()
    if not text:
        return jsonify({"error": "empty message"}), 400
    session = AgentSession.query.filter_by(program_id=pid).first()
    if session is None:
        session = AgentSession(program_id=pid)
        db.session.add(session)
        db.session.commit()
    session.last_seq = (session.last_seq or 0) + 1
    event = RuntimeEvent(program_id=pid, agent_session_id=session.id, seq=session.last_seq,
                         type="you", subtype="operator")
    event.payload = {"text": text}
    db.session.add(event)
    db.session.commit()
    from ..workspaces import append_console_event
    append_console_event(program, event.to_dict())

    resumed = False
    from .api import spawn_hunt_worker, worker_running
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
