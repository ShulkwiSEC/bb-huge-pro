import os
import re
import json
import socket
import uuid
import contextlib
from datetime import datetime, timezone
from pathlib import Path
from flask import (Blueprint, render_template, request, redirect, abort,
                   url_for, flash, current_app, jsonify)
from sqlalchemy import func, or_
from sqlalchemy.orm import selectinload
from .. import db
from ..services import mailclient
from ..services.priority import sort_findings, sort_hypotheses, sort_observations
from ..models import (
    ASSET_ENVIRONMENTS,
    ASSET_KINDS,
    CONFIDENCE_LEVELS,
    IDENTITY_STATUSES,
    Identity,
    AuthSession,
    ENDPOINT_PROTOCOLS,
    HYPOTHESIS_STATUSES,
    OBSERVATION_CATEGORIES,
    OBSERVATION_STATUSES,
    PLATFORMS,
    RECON_CATEGORIES,
    SEVERITIES,
    STATUSES,
    FIELDS,
    Asset,
    Endpoint,
    Artifact,
    Finding,
    Hypothesis,
    HuntLearningEvent,
    InboxMessage,
    Observation,
    Program,
    ProgramWebhook,
    WebhookCallback,
    ReconEntry,
    PipelineJob,
    TargetContext,
)
from ..pipelines.checkpoint import ACTIVE_JOB_STATES
from .auth import human_actor, login_required
from ..services.asset_detail import ENDPOINT_RENDER_CAP, sort_by_promise
from ..ui_fragments import requested_fragment, fragment_response


def _refresh_secrets(pid):
    """Rewrite the workspace secrets.md mirror after a UI identity change."""
    from ..workspaces import write_program_secrets
    program = Program.query.get(pid)
    if program is None:
        return
    try:
        write_program_secrets(program)
    except Exception:  # noqa: BLE001 - mirror is best-effort
        current_app.logger.exception("failed to refresh secrets.md for program %s", pid)

programs_bp = Blueprint("programs", __name__)


# ── List ──────────────────────────────────────────────────────────────────────

@programs_bp.route("/programs")
@login_required
def list_programs():
    fragment = requested_fragment({"programs-list"})
    programs = Program.query.order_by(Program.active.desc(), Program.name).all()
    stats = Program.stats_for_programs([p.id for p in programs])

    def counts(column, *where):
        q = db.session.query(column, func.count()).filter(*where).group_by(column)
        return dict(q.all())

    recon_counts = counts(ReconEntry.program_id)
    obs_open = counts(Observation.program_id, Observation.status.in_(["open", "testing"]))
    hyp_open = counts(Hypothesis.program_id, Hypothesis.status.in_(["open", "testing"]))
    inbox = counts(InboxMessage.program_id, InboxMessage.status == "pending")
    last = {}
    for column, stamp in [(Observation.program_id, Observation.updated_at),
                          (Hypothesis.program_id, Hypothesis.updated_at),
                          (Finding.program_id, Finding.updated_at),
                          (ReconEntry.program_id, ReconEntry.created_at)]:
        for pid, when in db.session.query(column, func.max(stamp)).group_by(column):
            if when and (pid not in last or when > last[pid]):
                last[pid] = when

    def plural(n, one, many=None):
        return f"{n} {one if n == 1 else many or one + 's'}"

    from ..services.program_overview import overview
    extra = overview(programs)
    now = datetime.now(timezone.utc)
    rows = {}
    for p in programs:
        s = stats[p.id]
        when = last.get(p.id) or p.updated_at
        if when and when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        age = (now - when).total_seconds() if when else None
        row = dict(obs_open=obs_open.get(p.id, 0), hyp_open=hyp_open.get(p.id, 0),
                   inbox=inbox.get(p.id, 0), recon=recon_counts.get(p.id, 0), age=age,
                   surface=extra[p.id]["surface"], sev=extra[p.id]["severity"], scan=extra[p.id]["scan"])
        row["sev_total"] = sum(row["sev"].values())
        scanning = row["scan"]["kind"] in {"running", "queued"}
        confirmed = s["by_status"]["confirmed"]
        if not p.active:
            row["heat"] = "paused"
        elif confirmed or row["inbox"]:
            row["heat"] = "needs"
        elif scanning or (age is not None and age < 7 * 86400):
            row["heat"] = "progress"
        else:
            row["heat"] = "idle"
        if not p.active:
            row["next"] = "Research paused"
        elif row["inbox"]:
            row["next"] = f"{plural(row['inbox'], 'operator question')} waiting"
        elif confirmed:
            row["next"] = f"{confirmed} confirmed · ready to report"
        elif not p.scope_in.strip():
            row["next"] = "Scope not set"
        elif scanning:
            row["next"] = "Scan queued" if row["scan"]["kind"] == "queued" else "Recon scan in progress"
        elif row["hyp_open"]:
            row["next"] = f"{plural(row['hyp_open'], 'hypothesis', 'hypotheses')} to validate"
        elif row["obs_open"]:
            row["next"] = f"{plural(row['obs_open'], 'observation')} to triage"
        elif not row["recon"] and not row["surface"]["hosts"]:
            row["next"] = "No recon yet"
        else:
            row["next"] = "Surface mapped · keep exploring"
        rows[p.id] = row
    totals = dict(
        scanning=sum(r["scan"]["kind"] == "running" for r in rows.values()), queued=sum(r["scan"]["kind"] == "queued" for r in rows.values()),
        hosts=sum(r["surface"]["hosts"] for r in rows.values()), live=sum(r["surface"]["live"] for r in rows.values()),
        endpoints=sum(r["surface"]["endpoints"] for r in rows.values()), findings=sum(r["sev_total"] for r in rows.values()),
        urgent=sum(r["sev"].get("critical", 0) + r["sev"].get("high", 0) for r in rows.values()),
    )
    if fragment:
        return fragment_response("programs/_list.html", programs=programs, program_stats=stats, rows=rows, totals=totals)
    return render_template("programs/list.html", programs=programs,
                           program_stats=stats, rows=rows, totals=totals)


@programs_bp.route("/programs/<int:pid>/active/toggle", methods=["POST"])
@login_required
def toggle_active(pid):
    program = Program.query.get_or_404(pid)
    program.active = not program.active
    db.session.commit()
    flash(f"{program.name} {'resumed' if program.active else 'paused'}.", "info")
    return redirect(url_for("programs.list_programs"))


LOGS_PAGE = 50  # log cards per page: only these runs' manifests are parsed for the Logs tab
RECENT_FINISHED = 100  # finished runs (besides every active one) read to build the tool table: bounds the work of each 4 s poll
_STATE_CACHE: dict = {}


def _ui_pipeline_path(program, run_id):
    workspace = Path(current_app.config["PROGRAMS_ROOT"]) / program.workspace_slug
    current = workspace / "pipelines" / ".state" / f"{run_id}.json"
    return current if current.is_file() else workspace / "recon" / ".pipeline" / f"{run_id}.json"


def _cached_state(program, job):
    """The run's manifest (None when gone/unreadable). Parsed once per file change, so an idle poll re-reads nothing."""
    from ..pipelines.checkpoint import load_state

    path = _ui_pipeline_path(program, job.run_id)
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if key not in _STATE_CACHE:
        try:
            state = load_state(path)
        except Exception:
            state = None
        if len(_STATE_CACHE) > 512:
            _STATE_CACHE.clear()
        _STATE_CACHE[key] = state
    return _STATE_CACHE[key]


def _effective_status(job, state) -> str:
    """What one run is really doing: running | queued | paused | killed | failed | completed.

    The manifest is the truth; the job row only answers when the manifest is gone. A lease that is gone is never 'running',
    and a run waiting for a worker is 'queued'.
    """
    from ..pipelines.checkpoint import lease_alive
    from ..pipelines.queue import booting

    if state is None:
        names = {"pending": "queued", "queued": "queued", "running": "running", "paused": "paused", "killed": "killed", "completed": "completed"}
        return names.get(job.status, "paused" if job.status in ACTIVE_JOB_STATES else "failed")
    status = state["status"]
    if status in {"pending", "running"}:
        if status == "running" and lease_alive(state.get("lease_owner")):
            return "running"
        return "running" if job.status == "running" and booting(state) else "queued"
    if status in {"completed", "killed", "failed"}:
        return status
    return "failed" if status == "completed_with_errors" else "paused"


def _stage_status(job, state, stage, tool, eff) -> str:
    """Status of one (stage, tool) row according to one run: not_started|queued|running|paused|completed|failed|killed|skipped|blocked."""
    from ..pipelines.control import _tool_match, current_stage

    own = state["stages"][stage]["status"]
    if own == "skipped":
        return "skipped"
    if own == "blocked_upstream":
        return "blocked"
    if own == "completed":
        return "completed"
    if own in {"completed_with_errors", "failed"}:
        return "failed"
    if eff == "completed":
        return "not_started"  # finished run that never reached this stage
    if state.get("selected_tool") or current_stage(state) == stage:
        if eff == "running" and not state.get("selected_tool") and not _tool_match(stage, tool)(state):
            return "queued"  # another tool of this stage is the one running; this one waits its turn
        return eff
    return "queued" if eff in {"running", "queued"} else "paused" if eff == "paused" else "not_started"  # a later stage of a live/parked run waits its turn


_ROW_RANK = ("running", "queued", "paused", "failed", "killed", "blocked")


def _row_status(statuses) -> str:
    for name in _ROW_RANK:
        if name in statuses:
            return name
    if statuses and all(status == "skipped" for status in statuses):
        return "skipped"
    return "completed" if statuses and all(status in {"completed", "skipped"} for status in statuses) else "not_started"


def _phase_status(rows, progress) -> str:
    status = _row_status({row["status"] for row in rows})
    return "partial" if status == "not_started" and progress["done"] else status


def _pipeline_context(program, jobs=None, page=1):
    """Everything the Pipeline and Logs tabs render. `jobs` overrides the program's job list (tests); `page` pages the log cards."""
    from ..pipelines.checkpoint import PIPELINE_PHASES, PIPELINE_PLANS, ScopeGuard, scope_excludes, scope_entries, scope_targets
    from ..pipelines.checkpoint.executor import RUNNABLE_TOOLS
    from ..pipelines.control import JOB_FINISHED, PARKED, _tool_match
    from ..pipelines.queue import worker_running

    worker_up = worker_running()
    workspace = Path(current_app.config["PROGRAMS_ROOT"]) / program.workspace_slug
    guard = ScopeGuard(scope_entries(program.scope_in, workspace), scope_excludes(program.scope_out, workspace))
    n_targets = len([target for target in scope_targets(scope_entries(program.scope_in, workspace)) if guard.allows(target)])

    # ── which runs to read: every active one + the newest finished ones; log cards read only their own page ──
    query = PipelineJob.query.filter_by(program_id=program.id)
    if jobs is None:
        ordered = query.order_by(PipelineJob.started_at.desc(), PipelineJob.id.desc())
        active = ordered.filter(PipelineJob.status.in_(ACTIVE_JOB_STATES)).all()
        recent = ordered.filter(PipelineJob.run_id.isnot(None), PipelineJob.status.notin_(ACTIVE_JOB_STATES)).limit(RECENT_FINISHED).all()
        total = query.count()
        counts = {"all": total, "active": len(active), "problem": query.filter(PipelineJob.status.in_({"failed", "killed", "completed_with_errors"})).count()}
        pages = max(1, -(-total // LOGS_PAGE))
        page = min(max(1, page), pages)
        visible = ordered.offset((page - 1) * LOGS_PAGE).limit(LOGS_PAGE).all()
    else:
        active = [job for job in jobs if job.status in ACTIVE_JOB_STATES]
        recent = [job for job in jobs if job.status not in ACTIVE_JOB_STATES and job.run_id]
        counts = {"all": len(jobs), "active": len(active), "problem": sum(job.status in {"failed", "killed", "completed_with_errors"} for job in jobs)}
        pages, page, visible = 1, 1, list(jobs)[:LOGS_PAGE]
    states = {}
    for job in {job.id: job for job in (*active, *recent, *visible)}.values():
        if job.run_id:
            states[job.run_id] = _cached_state(program, job)
    effective = {job.id: _effective_status(job, states.get(job.run_id)) for job in (*active, *recent, *visible)}

    # ── one current run per (target, selected tool): an active run outranks a newer finished one ──
    candidates = sorted([job for job in (*active, *recent) if states.get(job.run_id)], key=lambda job: job.status not in ACTIVE_JOB_STATES)
    best = {}
    for job in candidates:
        state = states[job.run_id]
        best.setdefault((state["target"], state.get("selected_tool")), job)
    current = list(best.values())
    live_runs = [job for job in active if states.get(job.run_id) and job.run_id]  # runs the control service will act on

    # ── tool rows: identity is (stage, tool) ──
    stage_counts, rows = {}, []
    for stage, tools in RUNNABLE_TOOLS.items():
        stage_runs = [job for job in current if stage in states[job.run_id]["stages"]]
        stage_counts[stage] = sum(states[job.run_id]["stages"][stage].get("count", 0) for job in stage_runs)
        for tool in tools:
            runs = [job for job in stage_runs if states[job.run_id].get("selected_tool") in (None, tool)]
            statuses = {job.id: _stage_status(job, states[job.run_id], stage, tool, effective[job.id]) for job in runs}
            status = _row_status(set(statuses.values()))
            matching = [(job, states[job.run_id]) for job in live_runs if stage in states[job.run_id]["stages"] and states[job.run_id]["status"] not in JOB_FINISHED and _tool_match(stage, tool)(states[job.run_id])]
            can_resume = any(state["status"] in PARKED for _, state in matching)
            note = next((states[job.run_id]["stages"][stage].get("error") for job in runs if statuses[job.id] == "blocked"), None) or next(
                (error.get("error") or error.get("warning") for job in runs for error in states[job.run_id]["stages"][stage].get("errors", ()) if error.get("warning")), None) or next(
                (job.error for job in runs if job.error and statuses[job.id] in {"paused", "failed", "killed"}), None)
            rows.append({
                "stage": stage, "name": tool, "key": f"{stage}:{tool}", "status": status, "runs": [(job, states[job.run_id]) for job in runs], "count": stage_counts[stage], "note": note,
                "can_run": bool(n_targets) and not matching and status not in {"running", "queued", "paused", "blocked"},
                "can_pause": any(state["status"] in {"pending", "running"} and not state.get("pause_requested") for _, state in matching),
                "can_kill": bool(matching), "can_resume": can_resume,
                "last_run_at": max((job.started_at for job in runs if job.started_at), default=None),
            })

    phases = []
    for phase in PIPELINE_PHASES:
        tools = [row for row in rows if row["stage"] in phase["stages"]]
        stage_status = {stage: _row_status({row["status"] for row in tools if row["stage"] == stage}) for stage in phase["stages"]}
        progress = {"done": sum(status in {"completed", "skipped"} for status in stage_status.values()), "total": len(phase["stages"])}
        phases.append({**phase, "status": _phase_status(tools, progress), "tools": tools, "count": sum(stage_counts.get(stage, 0) for stage in phase["stages"]),
                       "blocked": any(row["status"] == "blocked" for row in tools), "progress": progress})

    # ── summary: counts of current runs, controls enabled by what is really there ──
    group = [effective[job.id] for job in current] + [effective[job.id] for job in active if job.run_id is None or not states.get(job.run_id)]
    live, queued, paused = group.count("running"), group.count("queued"), group.count("paused")
    pipe = {"targets": n_targets, "live": live, "queued": queued, "paused": paused, "queued_n": queued, "done": group.count("completed"),
            "problem": group.count("failed") + group.count("killed"), "any_live": bool(live or queued), "any_active": bool(live or queued or paused),
            "can_run_all": bool(n_targets) and not (live or queued), "can_pause_all": bool(live or queued), "can_kill_all": bool(live or queued or paused),
            "worker_down": bool(queued) and not worker_up}

    # ── log cards ──
    for job in visible:
        sources = _log_sources(program, job)
        setattr(job, "log_sources", sources)
        setattr(job, "has_raw_log", bool(sources))
    focus = next((job for job in sorted(current, key=lambda job: effective[job.id] not in {"running", "queued", "paused"})), None)
    return dict(
        jobs=visible, jobs_total=counts["all"], job_counts=counts, jobs_page=page, jobs_pages=pages, pipeline_states={job.run_id: states.get(job.run_id) for job in visible if job.run_id},
        active_pipeline_state=states[focus.run_id] if focus else None, plans=[{**plan, "stage_count": len(plan["stages"])} for plan in PIPELINE_PLANS.values()],
        structured_phases=phases, pipe=pipe, pipeline_running=pipe["any_active"],
    )


def _log_sources(program, job) -> list[str]:
    """Names of the non-empty logs of a run, for the tail/download routes: job (worker stdout), run (audit trail), then one per stage."""
    from ..pipelines.checkpoint import run_log_path
    from ..pipelines.queue import LOG_DIR

    found = []
    with contextlib.suppress(OSError):
        if (LOG_DIR / f"job-{job.id}.log").stat().st_size:
            found.append("job")
    if job.run_id:
        with contextlib.suppress(OSError), os.scandir(run_log_path(_ui_pipeline_path(program, job.run_id)).parent) as entries:
            names = sorted(entry.name[:-4] for entry in entries if entry.name.endswith(".log") and _LOG_NAME.fullmatch(entry.name[:-4]) and entry.stat().st_size)
            found += sorted(names, key=lambda name: name != "run")
    return found


# ── Detail ────────────────────────────────────────────────────────────────────

@programs_bp.route("/programs/<int:pid>")
@login_required
def detail(pid):
    program  = Program.query.get_or_404(pid)
    names = {"pipeline", "program-logs", "program-surface", "program-identities",
             "program-observations", "program-hypotheses", "program-artifacts", "program-findings",
             "program-knowledge", "asset"}
    fragment = requested_fragment(names)
    if fragment == "asset":
        from ..services.asset_detail import asset_context

        host = (request.args.get("asset") or "").strip().lower()
        from ..services.asset_detail import priority

        asset_row = Asset.query.filter_by(program_id=pid, identifier=host).first()
        detail = asset_context(program, host)
        return fragment_response("programs/tabs/_asset.html", program=program, asset=asset_row, detail=detail,
            prio=priority(asset_row, (detail.get("dossier") or {}).get("cves"), detail.get("leads")) if asset_row else None)
    if fragment in {"pipeline", "program-logs"}:
        pipeline = _pipeline_context(program, page=request.args.get("logs_page", 1, type=int))
        if fragment == "pipeline":
            return fragment_response("programs/tabs/_pipeline_fragment.html", program=program, **pipeline)
        return fragment_response("programs/tabs/_logs.html", metadata={"counts": {"program-logs-count": pipeline["jobs_total"]}}, program=program, **pipeline)
    if fragment == "program-surface":
        from ..services.asset_detail import endpoint_page, sort_by_promise
        assets = Asset.query.filter_by(program_id=pid).order_by(Asset.kind, Asset.identifier).all()
        cves_by_host = _cves_by_host(program)
        assets = sort_by_promise(assets, cves_by_host)
        recon = ReconEntry.query.filter_by(program_id=pid).order_by(ReconEntry.category, ReconEntry.created_at.desc()).all()
        grouped = {}
        for row in recon:
            grouped.setdefault(row.category, []).append(row)
        endpoints, endpoints_total = endpoint_page(pid)
        return fragment_response("programs/tabs/_program_data_tabs.html", program=program, assets=assets,
            endpoints=endpoints, endpoints_total=endpoints_total, recon_grouped=grouped,
            cves_by_host=cves_by_host, **_hosts_context(program, assets, cves_by_host))
    if fragment == "program-knowledge":
        # Same context as the full-page render: the lesson form refreshes this
        # panel in place after it saves.
        return fragment_response("programs/tabs/_knowledge.html", program=program,
                                 **_knowledge_context(program))
    if fragment:
        context = dict(program=program, observation_categories=OBSERVATION_CATEGORIES,
            observation_statuses=OBSERVATION_STATUSES, hypothesis_statuses=HYPOTHESIS_STATUSES,
            confidence_levels=CONFIDENCE_LEVELS, severities=SEVERITIES, identity_statuses=IDENTITY_STATUSES)
        if fragment == "program-observations":
            context["observations"] = sort_observations(Observation.query.filter_by(program_id=pid).order_by(Observation.updated_at.desc()).all())
        elif fragment == "program-hypotheses":
            context["hypotheses"] = sort_hypotheses(Hypothesis.query.filter_by(program_id=pid).order_by(Hypothesis.updated_at.desc()).all())
            context["observations"] = sort_observations(Observation.query.filter_by(program_id=pid).order_by(Observation.updated_at.desc()).all())
        elif fragment == "program-artifacts":
            context["artifacts"] = Artifact.query.filter_by(program_id=pid).order_by(Artifact.uploaded_at.desc()).limit(50).all()
        elif fragment == "program-findings":
            context["findings"] = sort_findings(Finding.query.filter_by(program_id=pid).order_by(Finding.created_at.desc()).all())
        elif fragment == "program-identities":
            context["identities"] = Identity.query.filter_by(program_id=pid).order_by(Identity.label).all()
            context["sessions"] = [row.to_dict(include_secret=True) for row in AuthSession.query.filter_by(program_id=pid).order_by(AuthSession.label)]
        name = fragment.removeprefix('program-')
        count = len(context[name])
        return fragment_response(f"programs/tabs/_{name}.html", metadata={"counts": {
            f"program-{name}-count": count, f"program-{name}-total": count}}, **context)
    findings = sort_findings(Finding.query
                .filter_by(program_id=pid)
                .order_by(Finding.created_at.desc())
                .all())
    recon    = (ReconEntry.query
                .filter_by(program_id=pid)
                .order_by(ReconEntry.category, ReconEntry.created_at.desc())
                .all())
    assets = Asset.query.filter_by(program_id=pid).order_by(Asset.kind, Asset.identifier).all()
    from ..services.asset_detail import endpoint_page, sort_by_promise

    assets = sort_by_promise(assets, _cves_by_host(program))
    observations = sort_observations(
        Observation.query.filter_by(program_id=pid)
        .order_by(Observation.updated_at.desc())
        .all()
    )
    hypotheses = sort_hypotheses(
        Hypothesis.query.filter_by(program_id=pid)
        .order_by(Hypothesis.updated_at.desc())
        .all()
    )
    artifacts = (
        Artifact.query.filter_by(program_id=pid)
        .order_by(Artifact.uploaded_at.desc())
        .limit(50)
        .all()
    )
    identities = (
        Identity.query.filter_by(program_id=pid)
        .order_by(Identity.label)
        .all()
    )
    # Personal single-operator portal: surface captured sessions (cookies/headers)
    # in the UI, masked behind a Show toggle. include_secret decodes the JSON blobs.
    sessions = [
        s.to_dict(include_secret=True)
        for s in AuthSession.query.filter_by(program_id=pid)
        .order_by(AuthSession.label)
        .all()
    ]
    target_context = TargetContext.query.filter_by(program_id=pid).first()
    recon_grouped = {}
    for entry in recon:
        recon_grouped.setdefault(entry.category, []).append(entry)
    endpoints, endpoints_total = endpoint_page(pid)
    pipeline = _pipeline_context(program, page=request.args.get("logs_page", 1, type=int))
    webhooks = (
        ProgramWebhook.query.filter_by(program_id=pid)
        .order_by(ProgramWebhook.created_at.desc())
        .all()
    )
    webhook_callbacks = (
        WebhookCallback.query.join(ProgramWebhook)
        .filter(ProgramWebhook.program_id == pid)
        .order_by(WebhookCallback.received_at.desc())
        .limit(50)
        .all()
    )

    duplicate_hotspots = {
        "by_cwe": (
            db.session.query(Finding.cwe, db.func.count(Finding.id))
            .filter(Finding.program_id == pid, Finding.cwe.isnot(None))
            .group_by(Finding.cwe)
            .order_by(db.func.count(Finding.id).desc())
            .limit(5)
            .all()
        ),
        "by_target": (
            db.session.query(Finding.target, db.func.count(Finding.id))
            .filter(Finding.program_id == pid)
            .group_by(Finding.target)
            .order_by(db.func.count(Finding.id).desc())
            .limit(5)
            .all()
        ),
    }

    knowledge = _knowledge_context(program)
    asset_host = (request.args.get("asset") or "").strip().lower()
    if asset_host:
        from ..services.asset_detail import asset_context

        asset_view = asset_context(program, asset_host)
        asset_row = Asset.query.filter_by(program_id=pid, identifier=asset_host).first()
    else:
        asset_view, asset_row = None, None

    return render_template(
        "programs/detail.html",
        program=program,
        asset_host=asset_host, asset_view=asset_view, asset_row=asset_row,
        findings=findings,
        assets=assets,
        cves_by_host=_cves_by_host(program),
        **_hosts_context(program, assets, _cves_by_host(program)),
        observations=observations,
        hypotheses=hypotheses,
        artifacts=artifacts,
        identities=identities,
        sessions=sessions,
        identity_statuses=IDENTITY_STATUSES,
        target_context=target_context,
        **pipeline,
        endpoints=endpoints,
        endpoints_total=endpoints_total,
        webhooks=webhooks,
        webhook_callbacks=webhook_callbacks,
        duplicate_hotspots=duplicate_hotspots,
        recon_grouped=recon_grouped,
        recon_categories=RECON_CATEGORIES,
        observation_categories=OBSERVATION_CATEGORIES,
        observation_statuses=OBSERVATION_STATUSES,
        hypothesis_statuses=HYPOTHESIS_STATUSES,
        confidence_levels=CONFIDENCE_LEVELS,
        severities=SEVERITIES,
        statuses=STATUSES,
        asset_kinds=ASSET_KINDS,
        asset_environments=ASSET_ENVIRONMENTS,
        endpoint_protocols=ENDPOINT_PROTOCOLS,
        **knowledge,
    )


@programs_bp.get("/programs/<int:pid>/graph/view")
@login_required
def program_graph_view(pid):
    """Graph data for the portal explorer: same modes and filters as the API route (neighbors | chains | ontology).

    Neighbours: depth is clamped to 1..3 and limit to 50..500; without a `ref` and with a `kind` it lists
    that kind's nodes and the live edges touching them, loading only the entities it shows (not the whole
    program). Bad depth/limit/mode/as_of/min_confidence answer HTTP 400.
    """
    program = Program.query.get_or_404(pid)
    from ..models import TargetEntity, TargetRelationship
    from ..services import graph_ontology
    from ..services.recon_graph import (chains_from_args, graph_mode, graph_needs_rebuild, load_entities, neighbor_filters,
                                        query_graph, rebuild_graph)

    try:
        mode = graph_mode(request.args)
        depth = min(3, max(1, int(request.args.get("depth", 2))))
        limit = min(500, max(50, int(request.args.get("limit", 300))))
        if mode == "ontology":
            return jsonify(graph_ontology.ontology_dict())
        if graph_needs_rebuild(program):
            rebuild_graph(program, merge_shared=False)
        if mode == "chains":
            return jsonify(chains_from_args(pid, request.args))
        filters = neighbor_filters(request.args)
        requested_ref = (request.args.get("ref") or "").strip()
        ref = requested_ref or f"program:{program.workspace_slug or program.id}"
        kind = (request.args.get("kind") or "").strip()
        if kind and not requested_ref:
            matched = TargetEntity.query.filter_by(program_id=pid, kind=kind).order_by(TargetEntity.label).limit(limit).all()
            refs = [f"{node.kind}:{node.canonical_key}" for node in matched]
            relations = []
            if refs:
                wanted = {graph_ontology.canonical_predicate(t.strip()) or t.strip()
                          for t in ",".join(filter(None, [request.args.get("relation"), filters["predicate"]])).split(",") if t.strip()}
                query = TargetRelationship.query.filter(TargetRelationship.program_id == pid,
                    or_(TargetRelationship.source_ref.in_(refs), TargetRelationship.target_ref.in_(refs)))
                if not filters["include_invalid"]:  # retired tombstones are history, not part of the live graph
                    query = query.filter(TargetRelationship.invalid_at.is_(None), TargetRelationship.expired_at.is_(None))
                if wanted:
                    query = query.filter(TargetRelationship.relation.in_(wanted))
                relations = query.limit(limit * 4).all()
            included_refs = {*refs, *(edge.source_ref for edge in relations), *(edge.target_ref for edge in relations)}
            shown = load_entities(pid, included_refs)
            result = {"start": refs[0] if refs else None, "nodes": list(shown.values()),
                      "edges": [edge.to_dict() for edge in relations], "text": "", "kind_filter": kind}
        else:
            result = query_graph(pid, ref, depth, request.args.get("direction", "both"),
                                 request.args.get("relation"), kind or None, limit, **filters)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if "error" in result:
        return jsonify(result), 400
    live = (TargetRelationship.invalid_at.is_(None), TargetRelationship.expired_at.is_(None))
    latest_entity = TargetEntity.query.filter_by(program_id=pid).order_by(TargetEntity.created_at.desc()).first()
    result["summary"] = {
        "nodes": TargetEntity.query.filter_by(program_id=pid).count(),
        "edges": TargetRelationship.query.filter_by(program_id=pid).filter(*live).count(),
        "program_id": pid,
        "built_at": latest_entity.created_at.isoformat() if latest_entity and latest_entity.created_at else None,
        "kinds": dict(db.session.query(TargetEntity.kind, func.count(TargetEntity.id)).filter_by(program_id=pid).group_by(TargetEntity.kind).all()),
    }
    return jsonify(result)


@programs_bp.post("/programs/<int:pid>/graph/rebuild")
@login_required
def program_graph_rebuild(pid):
    from ..services.recon_graph import rebuild_graph
    return jsonify(rebuild_graph(Program.query.get_or_404(pid), merge_shared=False))


@programs_bp.post("/programs/<int:pid>/graph/events")
@login_required
def program_graph_learning_event(pid):
    program = Program.query.get_or_404(pid)
    from ..services.recon_graph import create_learning_event
    data = request.get_json(force=True, silent=True) or {}
    try:
        data["actor"] = human_actor()
        event = create_learning_event(program, data, "human")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"event": event.to_dict()}), 201


@programs_bp.get("/programs/<int:pid>/graph/source-records")
@login_required
def program_graph_source_records(pid):
    program = Program.query.get_or_404(pid)
    from ..services.recon_graph import read_source_records
    try:
        offset = int(request.args.get("offset", 0))
        limit = int(request.args.get("limit", 50))
        result = read_source_records(program, request.args.get("path", ""), offset, limit)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@programs_bp.get("/programs/<int:pid>/graph/review-queue")
@login_required
def program_graph_review_queue(pid):
    program = Program.query.get_or_404(pid)
    from ..services.recon_graph import graph_needs_rebuild, rebuild_graph, relationship_review_queue
    if graph_needs_rebuild(program):
        rebuild_graph(program, merge_shared=False)
    try:
        offset = int(request.args.get("offset", 0))
        limit = min(200, int(request.args.get("limit", 100)))
        result = relationship_review_queue(pid, offset, limit)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@programs_bp.get("/programs/<int:pid>/graph/unlinked-nodes")
@login_required
def program_graph_unlinked_nodes(pid):
    program = Program.query.get_or_404(pid)
    from ..services.recon_graph import graph_needs_rebuild, rebuild_graph, unlinked_node_queue
    if graph_needs_rebuild(program):
        rebuild_graph(program, merge_shared=False)
    try:
        offset = int(request.args.get("offset", 0))
        limit = min(200, int(request.args.get("limit", 100)))
        result = unlinked_node_queue(pid, offset, limit)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@programs_bp.get("/programs/<int:pid>/graph/contradictions")
@login_required
def program_graph_contradictions(pid):
    program = Program.query.get_or_404(pid)
    from ..services.recon_graph import graph_needs_rebuild, rebuild_graph, relationship_conflict_queue
    if graph_needs_rebuild(program):
        rebuild_graph(program, merge_shared=False)
    try:
        offset = int(request.args.get("offset", 0))
        limit = min(200, int(request.args.get("limit", 100)))
        result = relationship_conflict_queue(pid, offset, limit)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@programs_bp.get("/programs/<int:pid>/webhook-callbacks/<int:cid>")
@login_required
def webhook_callback_detail(pid, cid):
    callback = _program_callback(pid, cid)
    return jsonify(callback.to_dict(include_raw=True))


def _program_callback(pid, cid):
    return (
        WebhookCallback.query.join(ProgramWebhook)
        .filter(WebhookCallback.id == cid, ProgramWebhook.program_id == pid)
        .first_or_404()
    )


@programs_bp.post("/programs/<int:pid>/webhook-callbacks/<int:cid>/save")
@login_required
def save_webhook_callback(pid, cid):
    callback = _program_callback(pid, cid)
    original_name = f"webhook-callback-{callback.request_uuid}.json"
    existing = Artifact.query.filter_by(
        program_id=pid, original_name=original_name, source_tool="webhook.site"
    ).first()
    if existing:
        return jsonify({"artifact": existing.to_dict(), "created": False})

    stored = f"{uuid.uuid4().hex}.json"
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], stored)
    with open(path, "w", encoding="utf-8") as output:
        json.dump(callback.to_dict(include_raw=True), output, indent=2, ensure_ascii=False)
    artifact = Artifact(
        program_id=pid,
        finding_id=callback.webhook.finding_id,
        filename=stored,
        original_name=original_name,
        path=path,
        media_type="application/json",
        description=f"Saved webhook callback {callback.request_uuid}",
        source_tool="webhook.site",
    )
    db.session.add(artifact)
    db.session.commit()
    return jsonify({"artifact": artifact.to_dict(), "created": True}), 201


@programs_bp.post("/programs/<int:pid>/webhook-callbacks/<int:cid>/delete")
@login_required
def delete_webhook_callback(pid, cid):
    callback = _program_callback(pid, cid)
    webhook = callback.webhook
    if not webhook.webhook_token.startswith("demo-"):
        from mcp_servers.webhook import WebhookSiteError, delete_request
        try:
            delete_request(webhook.webhook_token, callback.request_uuid)
        except WebhookSiteError as exc:
            return jsonify({"error": str(exc)}), 502
    db.session.delete(callback)
    webhook.callback_count = max(0, webhook.callback_count - 1)
    db.session.commit()
    return jsonify({"deleted": cid})


def _wh_header(headers, name):
    val = headers.get(name) if isinstance(headers, dict) else None
    return ", ".join(map(str, val)) if isinstance(val, list) else val

def _wh_parse_ts(ts):
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except Exception:
        return None

def _wh_extract_id(url):
    try:
        from urllib.parse import urlparse, parse_qs
        return parse_qs(urlparse(url).query).get("id", [None])[0]
    except Exception:
        return None


@programs_bp.post("/programs/<int:pid>/webhooks/<int:wid>/refresh")
@login_required
def refresh_webhook_ui(pid, wid):
    hook = ProgramWebhook.query.filter_by(id=wid, program_id=pid).first_or_404()
    if hook.webhook_token.startswith("demo-"):
        return jsonify({"new": 0, "total": hook.callback_count})
    from mcp_servers.webhook import WebhookSiteError, get_requests
    try:
        requests_data = get_requests(hook.webhook_token)
    except WebhookSiteError as exc:
        return jsonify({"error": str(exc)}), 502
    existing = {c.request_uuid for c in WebhookCallback.query.filter_by(webhook_id=wid).all()}
    new_count = 0
    for req in requests_data:
        ruuid = req.get("uuid")
        if not ruuid or ruuid in existing:
            continue
        cb_url = req.get("url", "")
        hdrs = req.get("headers") or {}
        cb = WebhookCallback(
            webhook_id=wid,
            request_uuid=ruuid,
            callback_type=req.get("type", "http"),
            method=req.get("method"),
            source_ip=req.get("ip"),
            url=cb_url,
            identifier=_wh_extract_id(cb_url),
            user_agent=req.get("user_agent") or _wh_header(hdrs, "user-agent"),
            headers_json=json.dumps(hdrs),
            body_preview=str(req.get("content") or "")[:262144],
            raw_json=json.dumps(req),
            received_at=_wh_parse_ts(req.get("created_at")),
        )
        db.session.add(cb)
        db.session.flush()  # get cb.id before commit
        existing.add(ruuid)
        new_count += 1
    if new_count:
        hook.callback_count = (hook.callback_count or 0) + new_count
        hook.last_callback_at = datetime.now(timezone.utc)
    db.session.commit()

    # Return new callbacks so the JS can inject them without a page reload
    new_cbs = []
    if new_count:
        fresh = (
            WebhookCallback.query.filter_by(webhook_id=wid)
            .order_by(WebhookCallback.received_at.desc())
            .limit(new_count)
            .all()
        )
        for c in fresh:
            new_cbs.append({
                "id": c.id,
                "webhook_id": c.webhook_id,
                "method": c.method or c.callback_type.upper(),
                "source_ip": c.source_ip or "Unknown",
                "received_at": c.received_at.strftime("%m/%d %H:%M:%S") if c.received_at else "—",
                "identifier": c.identifier,
                "detail_url": url_for("programs.webhook_callback_detail", pid=pid, cid=c.id),
                "save_url":   url_for("programs.save_webhook_callback",   pid=pid, cid=c.id),
                "delete_url": url_for("programs.delete_webhook_callback", pid=pid, cid=c.id),
            })
    return jsonify({"new": new_count, "total": hook.callback_count, "callbacks": new_cbs})


# ── Add ───────────────────────────────────────────────────────────────────────

@programs_bp.route("/programs/add", methods=["GET", "POST"])
@login_required
def add_program():
    if request.method == "POST":
        tech_stack_raw = request.form.get("tech_stack", "")
        tech_stack = [t.strip() for t in tech_stack_raw.split(",") if t.strip()]
        
        from ..workspaces import choose_workspace_slug, ensure_program_workspace
        try:
            workspace_slug = choose_workspace_slug(
                request.form["name"], request.form.get("workspace_slug")
            )
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("programs.add_program"))

        p = Program(
            name        = request.form["name"].strip(),
            workspace_slug = workspace_slug,
            platform    = request.form.get("platform", "private"),
            folder      = request.form.get("folder", "").strip() or None,
            field       = request.form.get("field", "web"),
            summary     = request.form.get("summary", ""),
            tech_stack  = tech_stack,
            program_url = request.form.get("program_url", "").strip() or None,
            logo_url    = request.form.get("logo_url", "").strip() or None,
            scope_in    = request.form.get("scope_in", ""),
            scope_out   = request.form.get("scope_out", ""),
            notes       = request.form.get("notes", ""),
            active      = request.form.get("active") == "on",
        )
        db.session.add(p)
        db.session.commit()
        ensure_program_workspace(p)
        flash(f"Program '{p.name}' created ✓", "success")
        return redirect(url_for("programs.detail", pid=p.id))

    folders = sorted({p.folder for p in Program.query.with_entities(Program.folder).all() if p.folder})
    return render_template("programs/form.html",
                           program=None, platforms=PLATFORMS, fields=FIELDS, folders=folders)


# ── Edit ──────────────────────────────────────────────────────────────────────

@programs_bp.route("/programs/<int:pid>/edit", methods=["GET", "POST"])
@login_required
def edit_program(pid):
    p = Program.query.get_or_404(pid)

    if request.method == "POST":
        tech_stack_raw = request.form.get("tech_stack", "")
        tech_stack = [t.strip() for t in tech_stack_raw.split(",") if t.strip()]

        p.name        = request.form["name"].strip()
        p.platform    = request.form.get("platform", p.platform)
        p.folder      = request.form.get("folder", "").strip() or None
        p.field       = request.form.get("field", p.field)
        p.summary     = request.form.get("summary", p.summary)
        p.tech_stack  = tech_stack
        p.program_url = request.form.get("program_url", "").strip() or None
        p.logo_url    = request.form.get("logo_url", "").strip() or None
        p.scope_in    = request.form.get("scope_in", "")
        p.scope_out   = request.form.get("scope_out", "")
        p.notes       = request.form.get("notes", "")
        p.active      = request.form.get("active") == "on"
        p.updated_at  = datetime.now(timezone.utc)
        db.session.commit()
        from ..workspaces import ensure_program_workspace
        ensure_program_workspace(p)
        flash("Program updated ✓", "success")
        return redirect(url_for("programs.detail", pid=p.id))

    folders = sorted({q.folder for q in Program.query.with_entities(Program.folder).all() if q.folder})
    return render_template("programs/form.html",
                           program=p, platforms=PLATFORMS, fields=FIELDS, folders=folders)


# ── Delete ────────────────────────────────────────────────────────────────────

@programs_bp.route("/programs/<int:pid>/delete", methods=["POST"])
@login_required
def delete_program(pid):
    p = Program.query.get_or_404(pid)
    db.session.delete(p)
    db.session.commit()
    flash("Program deleted.", "info")
    return redirect(url_for("programs.list_programs"))


# ── Restart Automatic Scripts (Danger Zone) ───────────────────────────────────
#
# Re-runs subfinder + gau against this program's domain assets and imports
# fresh recon data in the background. Session-authed like every other page
# on this blueprint, but re-asks for the dev key anyway since this is an
# expensive, running-in-the-background action, not a quick edit.

@programs_bp.route("/programs/<int:pid>/scripts/restart", methods=["POST"])
@login_required
def restart_scripts(pid):
    program = Program.query.get_or_404(pid)

    if request.form.get("confirm_key", "") != current_app.config["DEV_KEY"]:
        flash("Incorrect key — scripts not restarted.", "error")
        return redirect(url_for("programs.detail", pid=pid) + "#logs")

    # The scripts are the pipeline's own stages: queue the full plan on the scan worker (never a thread in the web process).
    # Runs that are already active are left alone, so a second press cannot double-start anything.
    try:
        jobs = _start_plan(program, "full")
    except (ValueError, RuntimeError, OSError) as exc:
        db.session.rollback()
        flash(str(exc), "error")
    else:
        flash(f"Automatic scripts restarted: {_plan_summary(jobs)}.", "info")
    return redirect(url_for("programs.detail", pid=pid) + "#logs")


@programs_bp.route("/programs/<int:pid>/scripts/status")
@login_required
def scripts_status(pid):
    job = (
        PipelineJob.query.filter_by(program_id=pid, run_id=None)
        .order_by(PipelineJob.started_at.desc())
        .first()
    )
    return jsonify(job.to_dict() if job else {"status": "never_run"})


# ── Pipeline controls ─────────────────────────────────────────────────────────
# Every control below is a thin call into pipelines.control (the one control service shared with the REST API and MCP):
# it updates the manifest and the job row together, queues work for the worker, and answers {changed, skipped, errors, job_ids}.
# Nothing here redirects a POST to another POST.

CONTROL_ACTIONS = {"run", "pause", "stop", "kill", "resume"}


def _back(pid):
    """Back to the tab the control was pressed on (form field `anchor`: pipeline|logs)."""
    anchor = request.form.get("anchor")
    return redirect(url_for("programs.detail", pid=pid) + "#" + (anchor if anchor in {"pipeline", "logs"} else "pipeline"))


def _action(action, allowed=CONTROL_ACTIONS):
    if action not in allowed:
        abort(400, description=f"invalid pipeline action: {action}")
    return action


def _flash_result(label, result):
    """Tell the operator exactly what happened, from the control service's own counts."""
    for error in result["errors"][:3]:
        flash(error, "error")
    skipped = result["skipped"]
    reasons = f" ({'; '.join(skipped[:3])}{'; ...' if len(skipped) > 3 else ''})" if skipped else ""
    if result["changed"]:
        flash(f"{label}: {result['changed']} run{'s' if result['changed'] != 1 else ''} updated" + (f", {len(skipped)} skipped{reasons}" if skipped else "") + ".", "info")
    elif not result["errors"]:
        flash(f"{label}: nothing to do{reasons}.", "info")


def _control(pid, label, call):
    """Run one control call, flash its outcome, go back to the tab. Errors from the call become a flash, never a 500."""
    try:
        _flash_result(label, call())
    except (ValueError, RuntimeError, OSError) as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return _back(pid)


def _valid_plan(plan_id) -> bool:
    from ..pipelines.checkpoint import PIPELINE_PHASES, PIPELINE_PLANS
    from ..pipelines.checkpoint.executor import RUNNABLE_TOOLS

    kind, _, rest = plan_id.partition(":")
    if kind == "phase":
        return any(phase["id"] == rest for phase in PIPELINE_PHASES)
    if kind == "tool":
        stage, _, tool = rest.partition(":")
        return tool in RUNNABLE_TOOLS.get(stage, ())
    return plan_id in PIPELINE_PLANS


def _pull_portal(program, jobs, stage):
    """js_secret_mining reads the portal's own recon/assets/endpoints: export them into the workspace for the runs just started."""
    if stage != "js_secret_mining":
        return
    from ..pipelines.recon.sync import pull_portal

    for job in jobs:
        try:
            pull_portal(program, _ui_pipeline_path(program, job.run_id))
        except Exception:
            current_app.logger.warning("portal pull before js_secret_mining failed for run %s", job.run_id, exc_info=True)


def _start_plan(program, plan_id):
    from ..pipelines.control import start_plan

    jobs = start_plan(program, plan_id, triggered_by="web-ui")
    if plan_id.startswith("tool:"):
        _pull_portal(program, jobs, plan_id.split(":")[1])
    return jobs


def _plan_summary(jobs) -> str:
    from ..pipelines.checkpoint import ACTIVE_JOB_STATES

    live = sum(job.status in ACTIVE_JOB_STATES for job in jobs)
    return f"{live} of {len(jobs)} scope run{'s' if len(jobs) != 1 else ''} queued or running"


def _plan_response(pid, plan_id):
    if not _valid_plan(plan_id):
        abort(400, description=f"unknown plan: {plan_id}")
    program = Program.query.get_or_404(pid)
    try:
        jobs = _start_plan(program, plan_id)
    except (ValueError, RuntimeError, OSError) as exc:
        db.session.rollback()
        flash(str(exc), "error")
    else:
        flash(f"{plan_id}: {_plan_summary(jobs)}.", "info")
    return _back(pid)


@programs_bp.post("/programs/<int:pid>/pipelines/plan/<plan_id>/run")
@login_required
def start_plan_route(pid, plan_id):
    """plan_id: full | lightweight | phase:<id> | tool:<stage>:<tool>. Unknown plan: 400."""
    return _plan_response(pid, plan_id)


@programs_bp.post("/programs/<int:pid>/recon/pipeline/start")
@programs_bp.post("/programs/<int:pid>/pipelines/start")
@login_required
def start_pipeline(pid):
    """Legacy entry point (the programs list button): the plan comes from the form."""
    return _plan_response(pid, request.form.get("plan") or request.args.get("plan") or "full")


@programs_bp.post("/programs/<int:pid>/pipelines/all/<action>")
@login_required
def control_program_all(pid, action):
    from ..pipelines.control import control_program

    program = Program.query.get_or_404(pid)
    return _control(pid, f"{_action(action)} all", lambda: control_program(program, action, actor="web-ui"))


@programs_bp.post("/programs/<int:pid>/pipelines/phases/<phase_id>/<action>")
@login_required
def control_phase_route(pid, phase_id, action):
    from ..pipelines.checkpoint import PIPELINE_PHASES
    from ..pipelines.control import control_phase

    phase = next((item for item in PIPELINE_PHASES if item["id"] == phase_id), None)
    if phase is None:
        abort(404)
    program = Program.query.get_or_404(pid)
    return _control(pid, f"{phase['short_name']} {_action(action)}", lambda: control_phase(program, phase_id, action, actor="web-ui"))


def _tool_call(program, stage, tool, action):
    """One tool's control. Skip is not a control-service action (it settles a stage), so it goes through the run's own stage."""
    from ..pipelines.background import prepare_pipeline_jobs
    from ..pipelines.control import _merge, _result, control_job, control_tool

    if action != "skip":
        out = control_tool(program, stage, tool, action, actor="web-ui")
        if action == "run":
            _pull_portal(program, PipelineJob.query.filter(PipelineJob.id.in_(out["job_ids"])).all(), stage)
        return out
    out = _result()
    for job, _, _, _ in prepare_pipeline_jobs(program, "web-ui", [{"name": stage, "phase": "recon", "kind": "recon"}], selected_tool=tool):
        _merge(out, control_job(job, "skip", stage=stage, actor="web-ui"))
    return out


@programs_bp.post("/programs/<int:pid>/pipelines/stages/<stage>/tools/<tool>/<action>")
@login_required
def control_tool_route(pid, stage, tool, action):
    from ..pipelines.checkpoint.executor import RUNNABLE_TOOLS

    if tool not in RUNNABLE_TOOLS.get(stage, ()):
        abort(404)
    program = Program.query.get_or_404(pid)
    return _control(pid, f"{tool} ({stage}) {_action(action, CONTROL_ACTIONS | {'skip'})}", lambda: _tool_call(program, stage, tool, action))


@programs_bp.post("/programs/<int:pid>/pipelines/tools/bulk/<action>")
@login_required
def control_pipeline_tools_bulk(pid, action):
    """Selected rows, as `stage:tool` form values (a bare tool name is accepted only when it belongs to one stage)."""
    from ..pipelines.checkpoint.executor import RUNNABLE_TOOLS
    from ..pipelines.control import _merge, _result

    _action(action, CONTROL_ACTIONS | {"skip"})
    pairs = []
    for value in dict.fromkeys(request.form.getlist("tools")):
        stage, _, tool = value.partition(":")
        if not tool:
            owners = [name for name, tools in RUNNABLE_TOOLS.items() if value in tools]
            stage, tool = (owners[0], value) if len(owners) == 1 else (None, value)
        if tool not in RUNNABLE_TOOLS.get(stage, ()):
            abort(400, description=f"unknown tool selection: {value}")
        pairs.append((stage, tool))
    if not pairs:
        abort(400, description="no tools selected")
    program = Program.query.get_or_404(pid)

    def call():
        out = _result()
        for stage, tool in pairs:
            try:
                _merge(out, _tool_call(program, stage, tool, action))
            except (ValueError, RuntimeError, OSError) as exc:
                db.session.rollback()
                out["errors"].append(f"{tool} ({stage}): {exc}")
        return out

    return _control(pid, f"{action} on {len(pairs)} selected tool{'s' if len(pairs) != 1 else ''}", call)


@programs_bp.post("/programs/<int:pid>/pipelines/stages/<stage>/<action>")
@login_required
def start_pipeline_stage(pid, stage, action):
    """Run or skip ONE stage of the program's runs (creating them when needed)."""
    from ..pipelines.background import prepare_pipeline_jobs
    from ..pipelines.checkpoint import STAGES
    from ..pipelines.control import _merge, _result, control_job

    if action not in {"run", "skip"} or stage not in STAGES:
        abort(404)
    program = Program.query.get_or_404(pid)

    def call():
        out, jobs = _result(), []
        for job, _, _, _ in prepare_pipeline_jobs(program, "web-ui", force_new=request.form.get("new_run") == "1"):
            _merge(out, control_job(job, action, stage=stage, actor="web-ui"))
            jobs.append(job)
        if action == "run":
            _pull_portal(program, jobs, stage)
        return out

    return _control(pid, f"{stage.replace('_', ' ').title()} {action}", call)


@programs_bp.post("/programs/<int:pid>/pipelines/<run_id>/<action>")
@login_required
def control_run_route(pid, run_id, action):
    """Controls of one run (the Logs cards). `stage` (form) narrows run/skip to one stage."""
    from ..pipelines.control import control_job

    program = Program.query.get_or_404(pid)
    job = PipelineJob.query.filter_by(program_id=pid, run_id=run_id, resumable=True).first_or_404()
    stage = request.form.get("stage") or None

    def call():
        out = control_job(job, _action(action, CONTROL_ACTIONS | {"skip"}), stage=stage, actor="web-ui")
        if action == "run" and out["changed"]:
            _pull_portal(program, [job], stage)
        return out

    return _control(pid, f"{run_id} {action}", call)


# ── Logs: tail and download, never the whole file ─────────────────────────────

_LOG_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")


def _log_file(program, job, source):
    """The log file behind source `job` (worker stdout), `run` (audit trail) or a stage name; None when the run has none."""
    from ..pipelines.checkpoint import run_log_path
    from ..pipelines.queue import LOG_DIR

    if source == "job":
        return LOG_DIR / f"job-{job.id}.log"
    if not _LOG_NAME.fullmatch(source):
        abort(400, description="invalid log source")
    return run_log_path(_ui_pipeline_path(program, job.run_id), None if source == "run" else source) if job.run_id else None


def _tail(pid, job_id):
    from ..pipelines.checkpoint import redact_text, tail_log

    program = Program.query.get_or_404(pid)
    job = PipelineJob.query.filter_by(id=job_id, program_id=pid).first_or_404()
    source = request.args.get("source") or "job"
    try:
        offset = int(request.args["offset"]) if request.args.get("offset") not in (None, "") else None
        limit = int(request.args.get("limit") or 65536)
    except ValueError:
        abort(400, description="offset and limit must be integers")
    path = _log_file(program, job, source)
    sources = _log_sources(program, job)
    if path is None or not path.is_file():
        return jsonify(exists=False, chunk="", next_offset=0, size=0, source=source, sources=sources)
    chunk, next_offset, size = tail_log(path, offset, limit)
    return jsonify(exists=True, chunk=redact_text(chunk), next_offset=next_offset, size=size, source=source, sources=sources)


@programs_bp.get("/programs/<int:pid>/pipelines/jobs/<int:job_id>/log")
@login_required
def pipeline_log_tail(pid, job_id):
    """{exists, chunk, next_offset, size, source, sources}. No offset = the last `limit` bytes; poll with next_offset to follow a live log."""
    return _tail(pid, job_id)


@programs_bp.get("/programs/<int:pid>/pipelines/jobs/<int:job_id>/log/download")
@login_required
def pipeline_log_download(pid, job_id):
    program = Program.query.get_or_404(pid)
    job = PipelineJob.query.filter_by(id=job_id, program_id=pid).first_or_404()
    source = request.args.get("source") or "job"
    path = _log_file(program, job, source)
    if path is None or not path.is_file():
        abort(404)
    from flask import Response
    from ..pipelines.checkpoint import redact_text

    def lines():  # the tail endpoint redacts secrets; a download must not be the way around that
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                yield redact_text(line)

    name = f"{job.run_id or 'job-' + str(job.id)}-{source}.log"
    return Response(lines(), mimetype="text/plain", headers={"Content-Disposition": f'attachment; filename="{name}"', "X-Content-Type-Options": "nosniff"})


@programs_bp.get("/programs/<int:pid>/pipelines/jobs/<int:job_id>/raw_log")
@login_required
def pipeline_job_raw_log(pid, job_id):
    """Compatibility alias of the tail route (worker stdout): same JSON plus the old `log`/`job_id`/`status` keys."""
    response = _tail(pid, job_id)
    data = response.get_json()
    job = db.session.get(PipelineJob, job_id)
    data.update(log=data["chunk"], job_id=job_id, status=job.status, run_id=job.run_id)
    if not data["exists"]:
        data["error"] = "No raw execution log found for this job yet."
        return jsonify(data), 404
    return jsonify(data)


@programs_bp.post("/programs/<int:pid>/recon/pipeline/<run_id>/sync")
@programs_bp.post("/programs/<int:pid>/pipelines/<run_id>/sync")
@login_required
def sync_pipeline_run(pid, run_id):
    from ..pipelines.recon.sync import sync_pipeline
    program = Program.query.get_or_404(pid)
    PipelineJob.query.filter_by(program_id=pid, run_id=run_id, resumable=True).first_or_404()
    try:
        sync_pipeline(program, _ui_pipeline_path(program, run_id), request.form.get("direction", "both"))
        flash("Pipeline and portal synchronized.", "success")
    except (OSError, RuntimeError, ValueError) as exc:
        flash(f"Pipeline sync failed: {exc}", "error")
    return _back(pid)


@programs_bp.get("/programs/<int:pid>/recon/pipeline/<run_id>/state")
@programs_bp.get("/programs/<int:pid>/pipelines/<run_id>/state")
@login_required
def pipeline_state(pid, run_id):
    from ..pipelines import load_state
    program = Program.query.get_or_404(pid)
    PipelineJob.query.filter_by(program_id=pid, run_id=run_id, resumable=True).first_or_404()
    return jsonify(load_state(_ui_pipeline_path(program, run_id)))


@programs_bp.post("/programs/<int:pid>/recon/cve-lookup")
@login_required
def recon_cve_lookup(pid):
    # Session-authed twin of api.recon_cve_lookup (dev-key gated) for the
    # Reconnaissance tab's "Check CVEs" button — same underlying lookup, no
    # DEV_KEY exposed to the browser.
    from ..services import cve_lookup
    Program.query.get_or_404(pid)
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


# ── Knowledge: vault recall the lanes are handed ──────────────────────────────
#
# scripts/knowledge_recall.py feeds `## RECALLED KNOWLEDGE` in every dispatch
# brief. These routes show the operator what it would return for a task, list
# the program's private notes, and append an operator lesson back to the vault.

_KNOWLEDGE_RECALL_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "knowledge_recall.py"
_knowledge_module = None

# Secret material never reaches the vault note file: a lesson is copied into
# every future brief, so anything session-shaped is refused before it lands.
_LESSON_SECRET_RE = re.compile(
    r"cookie|authorization:|bearer\s|session=|password=|api_key|secret=|eyJ[\w-]{20,}",
    re.IGNORECASE,
)
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_BULLET_CHECKBOX_RE = re.compile(r"^\[[ xX]\]\s*")


def _knowledge_recall_module():
    """Load scripts/knowledge_recall.py once (hyphen-free, lazy like the rest)."""
    global _knowledge_module
    if _knowledge_module is None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("knowledge_recall", _KNOWLEDGE_RECALL_SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _knowledge_module = mod
    return _knowledge_module


def _knowledge_root():
    """Vault root: MEMORY_VAULT_ROOT when configured, else the repo root."""
    configured = current_app.config.get("MEMORY_VAULT_ROOT")
    return Path(configured) if configured else Path(current_app.root_path).parent


def _knowledge_program_dir(program):
    return _knowledge_root() / "memory" / "programs" / program.workspace_slug


def _first_heading(path):
    """Title of a note: its first `## ` section, else its `# ` heading."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")[:4000]
    except OSError:
        return ""
    fallback = ""
    for raw in text.splitlines():
        match = _HEADING_RE.match(raw.strip())
        if not match:
            continue
        if len(match.group(1)) > 1:
            return match.group(2)
        fallback = fallback or match.group(2)
    return fallback


def _knowledge_program_notes(program):
    """Markdown notes agents wrote into this program's private vault directory."""
    directory = _knowledge_program_dir(program)
    if not directory.is_dir():
        return []
    try:
        paths = sorted(path for path in directory.rglob("*.md") if path.is_file())
    except OSError:
        return []
    root = _knowledge_root()
    notes = []
    for path in paths:
        try:
            relative = path.relative_to(root).as_posix()
        except ValueError:
            continue
        notes.append({"title": _first_heading(path) or path.stem, "path": relative})
    return notes


def _knowledge_session_notes(program):
    """`## ` sections of the workspace notes.md that carry at least one bullet."""
    path = Path(current_app.config["PROGRAMS_ROOT"]) / program.workspace_slug / "notes.md"
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    sections = []
    current = None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            current = {"title": line[3:].strip(), "bullets": []}
            sections.append(current)
            continue
        if current is not None and line.startswith(("- ", "* ")):
            bullet = _BULLET_CHECKBOX_RE.sub("", line[2:].strip()).strip()
            if bullet:
                current["bullets"].append(bullet)
    return [section for section in sections if section["bullets"]]


def _knowledge_context(program):
    """Template context shared by the full page and the `program-knowledge` fragment."""
    return {
        "knowledge_program_notes": _knowledge_program_notes(program),
        "knowledge_session_notes": _knowledge_session_notes(program),
        "knowledge_vault_dir": f"memory/programs/{program.workspace_slug}",
    }


def _clean_lesson_field(value, limit, collapse=False):
    """Strip control characters, collapse whitespace (titles), cap the length."""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", value or "")
    text = re.sub(r"\s+", " ", text).strip() if collapse else text.strip()
    return text[:limit]


@programs_bp.post("/programs/<int:pid>/knowledge/recall")
@login_required
def knowledge_recall_preview(pid):
    # Preview what a specialist would be told and retain attributed recall feedback.
    program = Program.query.get_or_404(pid)
    data = request.get_json(force=True, silent=True) or {}
    task = (data.get("task") or "").strip()
    if not task:
        return jsonify({"error": "task is required"}), 400
    agent = (data.get("agent") or "").strip()

    hits, notice = [], ""
    try:
        found = _knowledge_recall_module().recall(
            _knowledge_root(), task, program=program.workspace_slug, agent=agent, limit=8)
        hits = [{"label": hit.label, "path": hit.path, "line": hit.line,
                 "excerpt": hit.excerpt} for hit in found]
    except Exception as exc:  # noqa: BLE001 - a vault problem must never break the tab
        notice = f"Vault recall unavailable: {exc}"[:200]

    recorded = 0
    learning_log_failed = False
    if not notice:
        ratings = {}
        for event in (HuntLearningEvent.query.filter_by(program_id=program.id, event_type="knowledge_recall")
                      .filter(HuntLearningEvent.outcome.in_(["helpful", "not_helpful"]))
                      .order_by(HuntLearningEvent.created_at.desc()).limit(500)):
            skill_ref = (event.details or {}).get("skill_ref")
            if not skill_ref:
                continue
            summary = ratings.setdefault(skill_ref, {"helpful": 0, "not_helpful": 0, "latest": None})
            summary[event.outcome] += 1
            if summary["latest"] is None:
                summary["latest"] = event.outcome
        for hit in hits:
            key = f"{hit.get('path') or ''}:{hit.get('line', 0)}"
            prior = ratings.get(key)
            if prior:
                hit["prior_feedback"] = {**prior, "total": prior["helpful"] + prior["not_helpful"]}

        from ..services.recon_graph import create_learning_event
        recalls = hits or [{"label": "No knowledge note matched", "path": "", "line": 0}]
        for hit in recalls:
            path = str(hit.get("path") or "")
            skill_ref = f"{path}:{hit.get('line', 0)}" if path else "knowledge:no_match"
            try:
                create_learning_event(program, {
                    "event_type": "knowledge_recall", "actor": human_actor(),
                    "subject_label": hit.get("label") or "Knowledge recall",
                    "skill_ref": skill_ref, "evidence_ref": path or None,
                    "consumer": agent or "human", "outcome": "inconclusive",
                    "rationale": f"Knowledge recall query for this program: {task[:3500]}",
                }, "human")
                recorded += 1
            except Exception:  # noqa: BLE001 - showing recall must survive a learning-ledger failure
                db.session.rollback()
                learning_log_failed = True
                current_app.logger.exception("Could not record program knowledge recall")

    payload = {"task": task, "hits": hits, "count": len(hits), "learning_events_recorded": recorded,
               "learning_log_failed": learning_log_failed}
    if notice:
        payload["notice"] = notice
    return jsonify(payload)


@programs_bp.post("/programs/<int:pid>/knowledge/lesson")
@login_required
def knowledge_add_lesson(pid):
    program = Program.query.get_or_404(pid)
    back = url_for("programs.detail", pid=pid) + "#knowledge"
    title = _clean_lesson_field(request.form.get("title", ""), 120, collapse=True)
    detail = _clean_lesson_field(request.form.get("detail", ""), 4000)

    if not title:
        flash("Refused: a lesson needs a title.", "error")
        return redirect(back)
    if _LESSON_SECRET_RE.search(f"{title}\n{detail}"):
        flash("Refused: lesson looks like it contains credentials or session material.", "error")
        return redirect(back)

    directory = _knowledge_program_dir(program)
    path = directory / "lessons.md"
    block = f"## {title}\n\n{detail}\n\n" if detail else f"## {title}\n\n"
    try:
        content = (path.read_text(encoding="utf-8") if path.is_file()
                   else f"# Lessons — {program.name}\n\n")
        if content and not content.endswith("\n"):
            content += "\n"
        directory.mkdir(parents=True, exist_ok=True)
        temporary = directory / f".lessons-{uuid.uuid4().hex}.md"
        temporary.write_text(content + block, encoding="utf-8")
        os.replace(temporary, path)
    except OSError as exc:
        flash(f"Lesson not saved: {exc.strerror or exc}", "error")
        return redirect(back)

    flash("Lesson saved ✓", "success")
    return redirect(back)


# ── Recon: Add ────────────────────────────────────────────────────────────────

def _recon_tab(category):
    if category not in RECON_CATEGORIES:
        return "domains"
    return {"subdomain": "domains", "technology": "technologies", "endpoint": "endpoints"}.get(category, f"recon-{category}")

@programs_bp.route("/programs/<int:pid>/recon/add", methods=["POST"])
@login_required
def add_recon(pid):
    Program.query.get_or_404(pid)
    value = request.form.get("value", "").strip()
    if value:
        r = ReconEntry(
            program_id = pid,
            category   = request.form.get("category", "subdomain"),
            value      = value,
            notes      = request.form.get("notes", ""),
            source     = request.form.get("source", "manual").strip() or "manual",
        )
        db.session.add(r)
        db.session.commit()
        flash("Recon entry added ✓", "success")
    return redirect(url_for("programs.detail", pid=pid) + "#" + _recon_tab(request.form.get("category", "subdomain")))


@programs_bp.route("/programs/<int:pid>/observations/add", methods=["POST"])
@login_required
def add_observation(pid):
    Program.query.get_or_404(pid)
    title = request.form.get("title", "").strip()
    if title:
        observation = Observation(
            program_id=pid,
            title=title,
            summary=request.form.get("summary", ""),
            category=request.form.get("category", "other"),
            status=request.form.get("status", "open"),
            agent=request.form.get("agent", "manual").strip() or "manual",
            source_tool=request.form.get("source_tool", "").strip() or None,
            confidence=request.form.get("confidence", "medium"),
        )
        db.session.add(observation)
        db.session.commit()
        flash("Observation added ✓", "success")
    else:
        flash("Observation title is required.", "error")
    return redirect(url_for("programs.detail", pid=pid) + "#observations")


@programs_bp.route("/programs/<int:pid>/hypotheses/add", methods=["POST"])
@login_required
def add_hypothesis(pid):
    Program.query.get_or_404(pid)
    title = request.form.get("title", "").strip()
    if title:
        observation_id = request.form.get("observation_id", type=int) or None
        if observation_id:
            observation = db.session.get(Observation, observation_id)
            if not observation or observation.program_id != pid:
                observation_id = None
        hypothesis = Hypothesis(
            program_id=pid,
            observation_id=observation_id,
            title=title,
            weakness_hint=request.form.get("weakness_hint", "").strip() or None,
            cwe=request.form.get("cwe", "").strip() or None,
            severity_hint=request.form.get("severity_hint", "").strip() or None,
            attack_path=request.form.get("attack_path", ""),
            impact_hypothesis=request.form.get("impact_hypothesis", ""),
            status=request.form.get("status", "open"),
            agent=request.form.get("agent", "manual").strip() or "manual",
            confidence=request.form.get("confidence", "medium"),
        )
        db.session.add(hypothesis)
        db.session.commit()
        flash("Hypothesis added ✓", "success")
    else:
        flash("Hypothesis title is required.", "error")
    return redirect(url_for("programs.detail", pid=pid) + "#hypotheses")


@programs_bp.route("/observations/<int:oid>/promote", methods=["POST"])
@login_required
def promote_observation(oid):
    observation = Observation.query.get_or_404(oid)
    hypothesis = Hypothesis(
        program_id=observation.program_id,
        observation_id=observation.id,
        title=request.form.get("title", "").strip() or observation.title,
        weakness_hint=request.form.get("weakness_hint", "").strip() or None,
        cwe=request.form.get("cwe", "").strip() or None,
        severity_hint=request.form.get("severity_hint", "").strip() or None,
        attack_path=request.form.get("attack_path", "").strip() or observation.summary,
        impact_hypothesis=request.form.get("impact_hypothesis", ""),
        status=request.form.get("status", "open"),
        agent=request.form.get("agent", "manual").strip() or observation.agent,
        confidence=request.form.get("confidence", "medium"),
    )
    observation.status = "promoted"
    observation.updated_at = datetime.now(timezone.utc)
    db.session.add(hypothesis)
    db.session.commit()
    flash("Observation promoted to hypothesis ✓", "success")
    return redirect(url_for("programs.detail", pid=observation.program_id) + "#hypotheses")


@programs_bp.route("/observations/<int:oid>/delete", methods=["POST"])
@login_required
def delete_observation(oid):
    observation = Observation.query.get_or_404(oid)
    pid = observation.program_id
    db.session.delete(observation)
    db.session.commit()
    flash("Observation deleted.", "info")
    return redirect(url_for("programs.detail", pid=pid) + "#observations")


@programs_bp.route("/hypotheses/<int:hid>/report", methods=["POST"])
@login_required
def update_hypothesis_report(hid):
    from ..workspaces import write_report_file

    hypothesis = Hypothesis.query.get_or_404(hid)
    content = request.form.get("report_markdown", "").strip()
    if not content:
        flash("Report content is required.", "error")
        return redirect(url_for("programs.detail", pid=hypothesis.program_id) + "#hypotheses")

    rel_path, error = write_report_file(
        hypothesis.program, content,
        existing_path=hypothesis.report_path, prefix="hyp-", record_id=hypothesis.id, title=hypothesis.title,
    )
    if error:
        flash(f"Could not save report: {error}", "error")
        return redirect(url_for("programs.detail", pid=hypothesis.program_id) + "#hypotheses")

    hypothesis.report_path = rel_path
    hypothesis.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    flash("Hypothesis report saved ✓", "success")
    return redirect(url_for("programs.detail", pid=hypothesis.program_id) + "#hypotheses")


@programs_bp.route("/hypotheses/<int:hid>/promote", methods=["POST"])
@login_required
def promote_hypothesis(hid):
    from ..services.evaluation import hypothesis_promotion_problem

    hypothesis = Hypothesis.query.get_or_404(hid)
    problem = hypothesis_promotion_problem(hypothesis)
    if problem:
        flash(problem["error"]["message"], "error")
        return redirect(url_for("programs.detail", pid=hypothesis.program_id) + "#hypotheses")
    if not hypothesis.report_path:
        flash("Promoting a hypothesis requires a report — add one above first.", "error")
        return redirect(url_for("programs.detail", pid=hypothesis.program_id) + "#hypotheses")
    target = request.form.get("target", "").strip() or hypothesis.program.name
    severity = request.form.get("severity", "").strip() or hypothesis.severity_hint or "medium"
    finding = Finding(
        program_id=hypothesis.program_id,
        hypothesis_id=hypothesis.id,
        title=request.form.get("title", "").strip() or hypothesis.title,
        target=target,
        platform=request.form.get("platform", "").strip() or hypothesis.program.platform,
        severity=severity,
        status="debugging",
        asset_id=hypothesis.asset_id,
        endpoint_id=hypothesis.endpoint_id,
        agent=request.form.get("agent", "manual").strip() or hypothesis.agent,
        cwe=request.form.get("cwe", "").strip() or hypothesis.cwe,
        cvss=None,
        confidence=request.form.get("confidence", "high"),
        report_path=hypothesis.report_path,
        victory_message=request.form.get("victory_message", ""),
    )
    hypothesis.status = "promoted"
    hypothesis.updated_at = datetime.now(timezone.utc)
    db.session.add(finding)
    db.session.commit()
    from ..utils import notify_finding_created
    notify_finding_created(finding)
    flash("Hypothesis promoted to finding ✓", "success")
    return redirect(url_for("findings.detail", fid=finding.id))


@programs_bp.route("/hypotheses/<int:hid>/delete", methods=["POST"])
@login_required
def delete_hypothesis(hid):
    hypothesis = Hypothesis.query.get_or_404(hid)
    pid = hypothesis.program_id
    db.session.delete(hypothesis)
    db.session.commit()
    flash("Hypothesis deleted.", "info")
    return redirect(url_for("programs.detail", pid=pid) + "#hypotheses")


@programs_bp.route("/artifacts/<int:artifact_id>/delete", methods=["POST"])
@login_required
def delete_artifact(artifact_id):
    artifact = Artifact.query.get_or_404(artifact_id)
    pid = artifact.program_id
    try:
        os.remove(artifact.path)
    except OSError:
        pass
    db.session.delete(artifact)
    db.session.commit()
    flash("Artifact deleted.", "info")
    return redirect(url_for("programs.detail", pid=pid) + "#artifacts")


def _program_findings(program):
    from ..services.pipeline_findings import program_findings
    from ..workspaces import ensure_program_workspace

    findings = program_findings(ensure_program_workspace(program))
    # severity first, newest first within a severity (the service sorts by host/title, which hides what just landed)
    from ..services.pipeline_findings import SEV_RANK

    leads = sorted(sorted(findings["leads"], key=lambda lead: lead.get("at") or "", reverse=True), key=lambda lead: SEV_RANK.get(lead.get("sev"), len(SEV_RANK)))
    return {**findings, "leads": leads}


def _hosts_context(program, assets, cves_by_host):
    """First page of the host navigator plus facet counts: what the Target tab renders inline."""
    from ..services.asset_detail import HOST_PAGE, host_facets, host_list, hosts_version
    from ..workspaces import program_workspace

    pf = _program_findings(program)
    page = host_list(assets, cves_by_host, {"sort": "priority"}, pf["by_host"])
    known = {a.identifier for a in assets}
    return {"facets": host_facets(assets, cves_by_host, pf["by_host"]), "host_rows": page["rows"], "prio_by_host": page["prio"],
            "host_total": page["total"], "host_size": HOST_PAGE, "hosts_version": hosts_version(program.id, program_workspace(program)),
            "pf": pf, "leads_by_host": pf["by_host"], "known_hosts": known}


@programs_bp.get("/programs/<int:pid>/leads.json")
@login_required
def leads_json(pid):
    """The same leads / surface / intel / changes the Target tab shows, as JSON for scripts and AI agents."""
    from flask import jsonify

    pf = _program_findings(Program.query.get_or_404(pid))
    return jsonify(leads=pf["leads"], surface=pf["surface"], intel=pf["intel"], changes=pf["changes"])


@programs_bp.post("/programs/<int:pid>/hosts")
@login_required
def hosts_page(pid):
    """One page of the host navigator (filter/sort/search happen here, so the browser never holds thousands of cards).
    mode=version returns only the change marker; mode=start returns the hottest untouched host."""
    from flask import jsonify, render_template
    from ..services.asset_detail import host_list, host_start, hosts_version
    from ..workspaces import program_workspace

    program = Program.query.get_or_404(pid)
    leads_by_host = _program_findings(program)["by_host"]
    spec = request.get_json(silent=True) or {}
    if spec.get("mode") == "version":
        return jsonify(version=hosts_version(pid, program_workspace(program)))
    assets = Asset.query.filter_by(program_id=pid).all()
    cves = _cves_by_host(program)
    if spec.get("mode") == "start":
        return jsonify(host=host_start(assets, cves, spec.get("exclude"), leads_by_host))
    page = host_list(assets, cves, spec, leads_by_host)
    html = render_template("programs/tabs/_host_cards.html", program=program, host_rows=page["rows"], prio_by_host=page["prio"],
                           cves_by_host=cves, leads_by_host=leads_by_host, select_first=False)
    return jsonify(html=html, total=page["total"], next=page["next"], version=hosts_version(pid, program_workspace(program)))


def _cves_by_host(program):
    """{host: [cve, ...]} from the generated dossier (candidates; `verified` set once nuclei confirmed)."""
    from ..workspaces import ensure_program_workspace
    path = ensure_program_workspace(program) / "recon" / "dossier.json"
    try:
        return {entry["host"]: entry.get("cves", []) for entry in json.loads(path.read_text(encoding="utf-8")) if entry.get("cves")}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


# ── Assets: screenshots ─────────────────────────────────────────────────────

@programs_bp.get("/programs/<int:pid>/screenshots/<path:rel>")
@login_required
def asset_screenshot(pid, rel):
    """Serve a pipeline screenshot; only PNGs under pipelines/<run>/httpx/screenshot/ of this program."""
    from flask import send_from_directory
    from ..workspaces import ensure_program_workspace

    program = Program.query.get_or_404(pid)
    parts = Path(rel).parts
    if len(parts) < 5 or parts[0] != "pipelines" or parts[2:4] != ("httpx", "screenshot") or not rel.endswith(".png"):
        abort(404)
    return send_from_directory(ensure_program_workspace(program), rel, max_age=3600)


# ── Assets: Add ─────────────────────────────────────────────────────────────

@programs_bp.route("/programs/<int:pid>/assets/add", methods=["POST"])
@login_required
def add_asset(pid):
    Program.query.get_or_404(pid)
    identifier = (request.form.get("identifier") or "").strip()
    if identifier:
        asset = Asset(
            program_id=pid,
            kind=request.form.get("kind", "other"),
            identifier=identifier,
            environment=request.form.get("environment", "unknown"),
            notes=request.form.get("notes", ""),
            active=request.form.get("active") == "on",
        )
        db.session.add(asset)
        db.session.commit()
        flash("Asset added ✓", "success")
    return redirect(url_for("programs.detail", pid=pid) + "#assets")


@programs_bp.route("/assets/<int:aid>/delete", methods=["POST"])
@login_required
def delete_asset(aid):
    asset = Asset.query.get_or_404(aid)
    pid = asset.program_id
    db.session.delete(asset)
    db.session.commit()
    flash("Asset deleted.", "info")
    return redirect(url_for("programs.detail", pid=pid) + "#assets")


@programs_bp.route("/assets/<int:aid>/endpoints/add", methods=["POST"])
@login_required
def add_endpoint(aid):
    asset = Asset.query.get_or_404(aid)
    path = (request.form.get("path") or "").strip()
    if path:
        endpoint = Endpoint(
            asset_id=aid,
            method=request.form.get("method", "GET"),
            path=path,
            protocol=request.form.get("protocol", "https"),
            content_type=request.form.get("content_type", "").strip() or None,
            auth_required=True if request.form.get("auth_required") == "on" else False if "auth_required" in request.form else None,
            discovered_by=request.form.get("discovered_by", "").strip() or None,
            notes=request.form.get("notes", ""),
        )
        db.session.add(endpoint)
        db.session.flush()  # resolve endpoint.asset before probing
        from ..services.endpoint_probe import maybe_probe_endpoint

        maybe_probe_endpoint(endpoint)
        db.session.commit()
        flash("Endpoint added ✓", "success")
    return redirect(url_for("programs.detail", pid=asset.program_id) + "#assets")


@programs_bp.route("/programs/<int:pid>/endpoints/probe", methods=["POST"])
@login_required
def probe_endpoints_route(pid):
    program = Program.query.get_or_404(pid)
    from ..services.endpoint_probe import maybe_probe_endpoints

    endpoints = Endpoint.query.join(Asset).filter(Asset.program_id == program.id).all()
    maybe_probe_endpoints(endpoints)
    db.session.commit()
    flash(f"Probed {len(endpoints)} endpoint(s) ✓", "success")
    return redirect(url_for("programs.detail", pid=pid) + "#endpoints")


@programs_bp.route("/endpoints/<int:eid>/delete", methods=["POST"])
@login_required
def delete_endpoint(eid):
    endpoint = Endpoint.query.get_or_404(eid)
    pid = endpoint.asset.program_id
    db.session.delete(endpoint)
    db.session.commit()
    flash("Endpoint deleted.", "info")
    return redirect(url_for("programs.detail", pid=pid) + "#assets")


# ── Identities: self-managed target accounts ──────────────────────────────────

@programs_bp.get("/programs/<int:pid>/identities/<int:iid>")
@login_required
def identity_profile(pid, iid):
    program = Program.query.get_or_404(pid)
    identity = Identity.query.filter_by(id=iid, program_id=pid).first_or_404()
    sessions = [
        s.to_dict(include_secret=True)
        for s in AuthSession.query.filter_by(program_id=pid, label=identity.label)
        .order_by(AuthSession.created_at.desc()).all()
    ]
    return render_template(
        "programs/identity_profile.html",
        program=program,
        identity=identity,
        sessions=sessions,
        identity_statuses=IDENTITY_STATUSES,
    )


@programs_bp.route("/programs/<int:pid>/self-registration/toggle", methods=["POST"])
@login_required
def toggle_self_registration(pid):
    program = Program.query.get_or_404(pid)
    program.self_registration_allowed = not program.self_registration_allowed
    db.session.commit()
    state = "enabled" if program.self_registration_allowed else "disabled"
    flash(f"Self-registration {state} for this program.", "info")
    return redirect(url_for("programs.detail", pid=pid) + "#identities")

@programs_bp.route("/programs/<int:pid>/identities/provision", methods=["POST"])
@login_required
def provision_identity(pid):
    program = Program.query.get_or_404(pid)
    if not program.self_registration_allowed:
        flash("Enable self-registration first (creating accounts may violate target policy).", "error")
        return redirect(url_for("programs.detail", pid=pid) + "#identities")
    label = (request.form.get("label") or "default").strip() or "default"
    provider = request.form.get("email_provider") or mailclient.DEFAULT_PROVIDER
    if Identity.query.filter_by(program_id=pid, label=label).first():
        flash(f"Identity label '{label}' already exists.", "error")
        return redirect(url_for("programs.detail", pid=pid) + "#identities")
    try:
        mailbox = mailclient.provision(provider=provider)
    except Exception as exc:
        flash(f"Email provisioning failed: {exc}", "error")
        return redirect(url_for("programs.detail", pid=pid) + "#identities")
    db.session.add(Identity(
        program_id=pid, label=label,
        email_address=mailbox["address"], email_provider=mailbox["provider"],
        email_password_encrypted=mailbox["password"], email_token_encrypted=mailbox.get("token"),
        login_url=request.form.get("login_url") or None,
        status="email_ready", created_by="web-ui",
    ))
    db.session.commit()
    _refresh_secrets(pid)
    flash(f"Provisioned {mailbox['address']} (label: {label}) ✓", "success")
    return redirect(url_for("programs.detail", pid=pid) + "#identities")


@programs_bp.route("/programs/<int:pid>/identities/add", methods=["POST"])
@login_required
def add_identity(pid):
    Program.query.get_or_404(pid)
    label = (request.form.get("label") or "default").strip() or "default"
    if Identity.query.filter_by(program_id=pid, label=label).first():
        flash(f"Identity label '{label}' already exists.", "error")
        return redirect(url_for("programs.detail", pid=pid) + "#identities")
    db.session.add(Identity(
        program_id=pid, label=label,
        email_address=request.form.get("email_address") or None,
        email_provider="manual",
        login_username_encrypted=request.form.get("login_username") or None,
        login_secret_encrypted=request.form.get("login_secret") or None,
        login_url=request.form.get("login_url") or None,
        status=request.form.get("status") or "active", created_by="web-ui",
        notes=request.form.get("notes", ""),
    ))
    db.session.commit()
    _refresh_secrets(pid)
    flash(f"Added identity '{label}' ✓", "success")
    return redirect(url_for("programs.detail", pid=pid) + "#identities")


@programs_bp.route("/identities/<int:iid>/update", methods=["POST"])
@login_required
def update_identity(iid):
    identity = Identity.query.get_or_404(iid)
    if request.form.get("status"):
        identity.status = request.form["status"]
    if "notes" in request.form:
        identity.notes = request.form.get("notes", "")
    db.session.commit()
    _refresh_secrets(identity.program_id)
    flash("Identity updated.", "info")
    return redirect(url_for("programs.detail", pid=identity.program_id) + "#identities")


@programs_bp.route("/identities/<int:iid>/delete", methods=["POST"])
@login_required
def delete_identity(iid):
    identity = Identity.query.get_or_404(iid)
    pid = identity.program_id
    db.session.delete(identity)
    db.session.commit()
    _refresh_secrets(pid)
    flash("Identity deleted.", "info")
    return redirect(url_for("programs.detail", pid=pid) + "#identities")


# ── Recon: Edit ───────────────────────────────────────────────────────────────

@programs_bp.route("/recon/<int:rid>/edit", methods=["GET", "POST"])
@login_required
def edit_recon(rid):
    r = ReconEntry.query.get_or_404(rid)
    if request.method == "POST":
        r.category = request.form.get("category", r.category)
        r.value    = request.form.get("value", r.value).strip()
        r.notes    = request.form.get("notes", "")
        r.source   = request.form.get("source", r.source)
        db.session.commit()
        flash("Recon entry updated ✓", "success")
        return redirect(url_for("programs.detail", pid=r.program_id) + "#" + _recon_tab(r.category))
    return render_template("programs/recon_entry_form.html",
                           entry=r, categories=RECON_CATEGORIES)


# ── Recon: Delete ─────────────────────────────────────────────────────────────

@programs_bp.route("/recon/<int:rid>/delete", methods=["POST"])
@login_required
def delete_recon(rid):
    r = ReconEntry.query.get_or_404(rid)
    pid = r.program_id
    db.session.delete(r)
    db.session.commit()
    flash("Recon entry deleted.", "info")
    return redirect(url_for("programs.detail", pid=pid) + "#" + _recon_tab(r.category))


def _sync_inspectiv_assets(program, scope_in_text):
    """Upsert one Asset per in-scope domain for a synced Inspectiv program."""
    seen = {a.identifier: a for a in program.assets}
    count = 0
    for line in (scope_in_text or "").splitlines():
        domain = line.strip()
        if not domain:
            continue
        kind = "subdomain" if domain.count(".") > 1 else "domain"
        existing = seen.get(domain)
        if existing:
            if not existing.active:
                existing.active = True
                existing.deprecated_at = None
            continue
        db.session.add(Asset(
            program_id=program.id,
            kind=kind,
            identifier=domain,
            environment="prod",
            notes="Imported from Inspectiv program scope",
            active=True,
        ))
        count += 1
    return count


# ── Inspectiv program sync ────────────────────────────────────────────────────

_LOGO_CONTENT_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/svg+xml": ".svg",
    "image/x-icon": ".ico",
    "image/vnd.microsoft.icon": ".ico",
}
def _self_host_inspectiv_logo(program, image_url):
    """Give program a same-origin logo at /static/logos/<slug>.<ext>.

    Remote listing URLs are never stored (same reason as the bugbounty.sa
    avatar: signed/expiring links go stale). Operator/agent-provided art for
    the slug is reused as-is. Download failures leave the row untouched.
    """
    import requests

    dest_dir = Path(current_app.root_path) / "static" / "logos"
    dest_dir.mkdir(parents=True, exist_ok=True)
    slug = program.workspace_slug
    existing = sorted(p for p in dest_dir.glob(f"{slug}.*") if p.is_file())
    if existing:
        if not program.logo_url:
            program.logo_url = f"/static/logos/{existing[0].name}"
        return
    if not image_url:
        return
    try:
        resp = requests.get(image_url, timeout=15)
        resp.raise_for_status()
        if len(resp.content) > 3 * 1024 * 1024:
            return
        ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        ext = _LOGO_CONTENT_TYPES.get(ctype, ".png")
    except Exception:
        return
    dest = dest_dir / f"{slug}{ext}"
    dest.write_bytes(resp.content)
    program.logo_url = f"/static/logos/{dest.name}"


@programs_bp.route("/programs/sync/inspectiv", methods=["POST"])
@login_required
def sync_inspectiv():
    """Pull every Inspectiv program (and its scope) into local Program rows.

    Upsert key: program name. A same-named program on another platform is left
    untouched and reported as skipped. Runs a couple of requests per program
    (~10-20 s for the full catalog); scope_in is refreshed on re-sync.
    """
    import time as _time

    from .. import inspectiv as inspectiv_api
    from ..workspaces import ensure_handwritten_files, ensure_program_workspace

    try:
        summaries = list(inspectiv_api.iter_all_programs())
    except inspectiv_api.InspectivError as e:
        flash(str(e), "error")
        return redirect(url_for("programs.list_programs"))

    def listing_name(row):
        """Program name = listing title without the '(Updated …)' suffix;
        company_name is only the parent org (Razer has 7 distinct programs)."""
        import re as _re

        title = _re.sub(r"\s*\(Updated[^)]*\)\s*$", "", (row.get("title") or "").strip())
        return title or (row.get("company_name") or "").strip()

    created = updated = skipped = failed = 0
    for row in summaries:
        name = listing_name(row)
        uuid = row.get("uuid") or ""
        if not name or not uuid:
            continue

        existing = Program.query.filter_by(name=name).first()
        if existing and (existing.platform or "").lower() != "inspectiv":
            skipped += 1
            continue

        scope_in = ""
        detail = {}
        try:
            detail = inspectiv_api.get_program_detail(uuid)
            scope_in = "\n".join(detail.get("domains") or [])
        except inspectiv_api.InspectivError:
            failed += 1  # still record the program, just without scope
        _time.sleep(0.12)  # stay under the 10 req/s cap

        payout = detail.get("payout_range") or row.get("payout_range") or ""
        notes = (
            f"Inspectiv UUID: {uuid}\n"
            f"Company: {row.get('company_name')}\n"
            f"Listing: {row.get('title')}\n"
            f"Payout range: {payout}\n"
            f"Status: {row.get('status')}\n"
            f"Bounties — critical {detail.get('critical')} / high {detail.get('high')}"
            f" / medium {detail.get('medium')} / low {detail.get('low')}"
        )
        program_url = f"https://app.inspectiv.com/programs/{uuid}"
        summary = (row.get("short_description") or "").strip()
        # Pre-signed S3 logo URL from the program detail; self-hosted below.
        logo = detail.get("image") or ""

        if existing:
            existing.program_url = program_url
            # Keep the stored scope when the detail fetch failed (empty
            # scope_in) so a re-sync never wipes curated scope data.
            if scope_in:
                existing.scope_in = scope_in
            existing.summary = summary
            existing.notes = notes
            existing.active = bool(row.get("active")) and not row.get("frozen")
            _self_host_inspectiv_logo(existing, logo)
            _sync_inspectiv_assets(existing, existing.scope_in)
            ensure_handwritten_files(existing, Path(current_app.config["PROGRAMS_ROOT"]) / existing.workspace_slug)
            updated += 1
            continue

        program = Program(
            name=name,
            workspace_slug=choose_sync_workspace_slug(name),
            platform="Inspectiv",
            program_url=program_url,
            scope_in=scope_in,
            summary=summary,
            notes=notes,
            active=bool(row.get("active")) and not row.get("frozen"),
        )
        db.session.add(program)
        try:
            db.session.commit()
            _self_host_inspectiv_logo(program, logo)
            _sync_inspectiv_assets(program, scope_in)
            workspace = ensure_program_workspace(program)
            ensure_handwritten_files(program, workspace)
            db.session.commit()
            created += 1
        except Exception:
            db.session.rollback()
            failed += 1

    # Logo backfill: fill program rows created by older syncs (logo_url empty)
    # from already-self-hosted art or the listing image. Never overwrites.
    _backfilled_logos = 0
    for existing in Program.query.filter(Program.logo_url == "").all():
        if (existing.platform or "").lower() != "inspectiv":
            continue
        before = existing.logo_url
        _self_host_inspectiv_logo(existing, "")
        if existing.logo_url and existing.logo_url != before:
            _backfilled_logos += 1
    db.session.commit()

    flash(
        f"Inspectiv sync: {created} new, {updated} updated, "
        f"{skipped} skipped (name used by another platform), {failed} failed"
        + (f", {_backfilled_logos} logo(s) backfilled" if _backfilled_logos else "")
        + ".",
        "success" if not failed else "error",
    )
    return redirect(url_for("programs.list_programs"))


def choose_sync_workspace_slug(name):
    """Unique kebab slug for a synced program (falls back to -2, -3, …)."""
    from ..workspaces import choose_workspace_slug

    base = slugify_sync(name) or "inspectiv-program"
    candidate = base
    n = 2
    while Program.query.filter_by(workspace_slug=candidate).first():
        candidate = f"{base}-{n}"
        n += 1
    return candidate


def slugify_sync(name):
    import re as _re

    return _re.sub(r"-{2,}", "-", _re.sub(r"[^a-z0-9]+", "-", name.lower())).strip("-")
