import os
import json
import uuid
import threading
from datetime import datetime, timezone
from pathlib import Path
from flask import (Blueprint, render_template, request, redirect,
                   url_for, flash, current_app, jsonify)
from sqlalchemy import func
from .. import db
from .. import mailclient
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
    InboxMessage,
    Observation,
    Program,
    ProgramWebhook,
    WebhookCallback,
    ReconEntry,
    ReconJob,
    TargetContext,
)
from ..recon_runner import run_recon_job
from .auth import login_required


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
    programs = Program.query.order_by(Program.active.desc(), Program.name).all()
    stats = {p.id: p.stats() for p in programs}

    def counts(column, *where):
        q = db.session.query(column, func.count()).filter(*where).group_by(column)
        return dict(q.all())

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

    now = datetime.now(timezone.utc)
    rows = {}
    for p in programs:
        s = stats[p.id]
        when = last.get(p.id) or p.updated_at
        if when and when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        age = (now - when).total_seconds() if when else None
        row = dict(obs_open=obs_open.get(p.id, 0), hyp_open=hyp_open.get(p.id, 0),
                   inbox=inbox.get(p.id, 0), recon=len(p.recon), age=age)
        confirmed = s["by_status"]["confirmed"]
        if not p.active:
            row["heat"] = "paused"
        elif confirmed or row["inbox"]:
            row["heat"] = "needs"
        elif age is not None and age < 7 * 86400:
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
        elif row["hyp_open"]:
            row["next"] = f"{plural(row['hyp_open'], 'hypothesis', 'hypotheses')} to validate"
        elif row["obs_open"]:
            row["next"] = f"{plural(row['obs_open'], 'observation')} to triage"
        elif not row["recon"]:
            row["next"] = "No recon yet"
        else:
            row["next"] = "Surface mapped · keep exploring"
        rows[p.id] = row
    return render_template("programs/list.html", programs=programs,
                           program_stats=stats, rows=rows)


@programs_bp.route("/programs/<int:pid>/active/toggle", methods=["POST"])
@login_required
def toggle_active(pid):
    program = Program.query.get_or_404(pid)
    program.active = not program.active
    db.session.commit()
    flash(f"{program.name} {'resumed' if program.active else 'paused'}.", "info")
    return redirect(url_for("programs.list_programs"))


# ── Detail ────────────────────────────────────────────────────────────────────

@programs_bp.route("/programs/<int:pid>")
@login_required
def detail(pid):
    program  = Program.query.get_or_404(pid)
    findings = (Finding.query
                .filter_by(program_id=pid)
                .order_by(Finding.created_at.desc())
                .all())
    recon    = (ReconEntry.query
                .filter_by(program_id=pid)
                .order_by(ReconEntry.category, ReconEntry.created_at.desc())
                .all())
    assets = (
        Asset.query.filter_by(program_id=pid)
        .order_by(Asset.kind, Asset.identifier)
        .all()
    )
    observations = (
        Observation.query.filter_by(program_id=pid)
        .order_by(Observation.updated_at.desc())
        .all()
    )
    hypotheses = (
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
    recon_jobs = (
        ReconJob.query.filter_by(program_id=pid)
        .order_by(ReconJob.started_at.desc())
        .limit(50)
        .all()
    )
    recon_job = recon_jobs[0] if recon_jobs else None
    pipeline_states = {}
    from ..recon_pipeline import load_state
    pipeline_dir = Path(current_app.config["PROGRAMS_ROOT"]) / program.workspace_slug / "recon" / ".pipeline"
    for job in recon_jobs:
        if not job.run_id:
            continue
        try:
            pipeline_states[job.run_id] = load_state(pipeline_dir / f"{job.run_id}.json")
        except Exception:
            pipeline_states[job.run_id] = None
    recon_grouped = {}
    for entry in recon:
        recon_grouped.setdefault(entry.category, []).append(entry)
    from ..recon_pipeline import scope_entries, scope_targets
    workspace = Path(current_app.config["PROGRAMS_ROOT"]) / program.workspace_slug
    scoped_targets = scope_targets(scope_entries(program.scope_in, workspace))
    endpoints = [endpoint for asset in assets for endpoint in asset.endpoints]
    active_state = next((pipeline_states.get(job.run_id) for job in recon_jobs if job.run_id and pipeline_states.get(job.run_id)), None)
    from ..recon_pipeline.checkpoint import STAGE_TOOLS, stage_display_status
    phase_labels = {
        "discovery": "Passive Recon", "liveness": "Active Discovery",
        "historical_urls": "URL Collection", "js_secret_mining": "JS Analysis",
        "misconfig_scan": "Misconfiguration",
    }
    phases = []
    for stage_name, tools in STAGE_TOOLS.items():
        stage = active_state["stages"][stage_name] if active_state else {"status": "pending", "tools": []}
        tool_versions = {tool["name"]: tool.get("version") for tool in stage.get("tools", [])}
        status = stage["status"]
        display = stage_display_status(status)
        phases.append({"name": stage_name, "label": phase_labels[stage_name], "status": status, "display": display.lower(), "output_file": stage.get("output_file"), "count": stage.get("count", 0), "modules": [
            {"name": tool, "status": "Skipped" if tool_versions.get(tool) == "missing" else display}
            for tool in tools
        ]})
    completed_phases = sum(phase["status"] in {"completed", "completed_with_errors", "failed"} for phase in phases)
    current_phase = min(completed_phases + 1, len(phases)) if phases else 0
    pipeline_metrics = ([{"label": "Assets", "value": len(assets)}, {"label": "Endpoints", "value": len(endpoints)}]
                        + [{"label": category.replace("_", " ").title(), "value": len(entries)} for category, entries in sorted(recon_grouped.items())])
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

    return render_template(
        "programs/detail.html",
        program=program,
        findings=findings,
        assets=assets,
        observations=observations,
        hypotheses=hypotheses,
        artifacts=artifacts,
        identities=identities,
        sessions=sessions,
        identity_statuses=IDENTITY_STATUSES,
        target_context=target_context,
        recon_job=recon_job,
        recon_jobs=recon_jobs,
        pipeline_states=pipeline_states,
        active_pipeline_state=active_state,
        scoped_targets=scoped_targets,
        pipeline_phases=phases,
        pipeline_metrics=pipeline_metrics,
        pipeline_progress={"phase": current_phase if active_state else 0, "total": len(phases), "percent": current_phase * 20 if active_state else 0},
        endpoints=endpoints,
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
    )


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

    return render_template("programs/form.html",
                           program=None, platforms=PLATFORMS, fields=FIELDS)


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

    return render_template("programs/form.html",
                           program=p, platforms=PLATFORMS, fields=FIELDS)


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
    Program.query.get_or_404(pid)

    confirm_key = request.form.get("confirm_key", "")
    if confirm_key != current_app.config["DEV_KEY"]:
        flash("Incorrect key — scripts not restarted.", "error")
        return redirect(url_for("programs.detail", pid=pid) + "#logs")

    already_running = ReconJob.query.filter_by(program_id=pid, status="running").first()
    if already_running:
        flash("A recon job is already running for this program — wait for it to finish.", "error")
        return redirect(url_for("programs.detail", pid=pid) + "#logs")

    job = ReconJob(program_id=pid, status="running", triggered_by="web-ui")
    db.session.add(job)
    db.session.commit()

    app_obj = current_app._get_current_object()
    threading.Thread(target=run_recon_job, args=(app_obj, job.id), daemon=True).start()

    flash("Automatic scripts restarted — running in the background.", "info")
    return redirect(url_for("programs.detail", pid=pid) + "#logs")


@programs_bp.route("/programs/<int:pid>/scripts/status")
@login_required
def scripts_status(pid):
    job = (
        ReconJob.query.filter_by(program_id=pid)
        .order_by(ReconJob.started_at.desc())
        .first()
    )
    return jsonify(job.to_dict() if job else {"status": "never_run"})


def _ui_pipeline_path(program, run_id):
    return Path(current_app.config["PROGRAMS_ROOT"]) / program.workspace_slug / "recon" / ".pipeline" / f"{run_id}.json"


def _ui_start_pipeline_thread(job, state_path):
    from ..recon_pipeline.background import run_pipeline_job
    app = current_app._get_current_object()
    threading.Thread(target=run_pipeline_job, args=(app, job.id, str(state_path)), daemon=True).start()


@programs_bp.post("/programs/<int:pid>/recon/pipeline/start")
@login_required
def start_pipeline(pid):
    from ..recon_pipeline.background import prepare_pipeline_jobs
    program = Program.query.get_or_404(pid)
    try:
        prepared = prepare_pipeline_jobs(program, "web-ui")
    except (ValueError, RuntimeError) as exc:
        flash(str(exc), "error")
        return redirect(url_for("programs.detail", pid=pid) + "#pipeline")
    for job, state_path, _, _ in prepared:
        _ui_start_pipeline_thread(job, state_path)
    created = sum(item[3] for item in prepared)
    flash(f"Recon started for {len(prepared)} scope target{'s' if len(prepared) != 1 else ''}." if created else "Attached to all active scope runs.", "info")
    return redirect(url_for("programs.detail", pid=pid) + "#pipeline")


@programs_bp.post("/programs/<int:pid>/recon/pipeline/<run_id>/resume")
@login_required
def resume_pipeline(pid, run_id):
    from ..recon_pipeline import mutate_state
    program = Program.query.get_or_404(pid)
    job = ReconJob.query.filter_by(program_id=pid, run_id=run_id, resumable=True).first_or_404()
    state_path = _ui_pipeline_path(program, run_id)
    if not state_path.is_file():
        flash("Pipeline state file is missing.", "error")
    else:
        mutate_state(state_path, lambda state: state.update(pause_requested=False, status="running"))
        _ui_start_pipeline_thread(job, state_path)
        flash("Resume requested from the last committed work unit.", "info")
    return redirect(url_for("programs.detail", pid=pid) + "#pipeline")


@programs_bp.post("/programs/<int:pid>/recon/pipeline/<run_id>/pause")
@login_required
def pause_pipeline(pid, run_id):
    from ..recon_pipeline import mutate_state
    program = Program.query.get_or_404(pid)
    ReconJob.query.filter_by(program_id=pid, run_id=run_id, resumable=True).first_or_404()
    state_path = _ui_pipeline_path(program, run_id)
    mutate_state(state_path, lambda state: state.update(pause_requested=True, status="paused"))
    flash("Pause requested; the current work unit will finish safely.", "info")
    return redirect(url_for("programs.detail", pid=pid) + "#pipeline")


@programs_bp.post("/programs/<int:pid>/recon/pipeline/<run_id>/sync")
@login_required
def sync_pipeline_run(pid, run_id):
    from ..recon_pipeline.sync import sync_pipeline
    program = Program.query.get_or_404(pid)
    ReconJob.query.filter_by(program_id=pid, run_id=run_id, resumable=True).first_or_404()
    try:
        sync_pipeline(program, _ui_pipeline_path(program, run_id), request.form.get("direction", "both"))
        flash("Pipeline and portal synchronized.", "success")
    except (OSError, RuntimeError, ValueError) as exc:
        flash(f"Pipeline sync failed: {exc}", "error")
    return redirect(url_for("programs.detail", pid=pid) + "#pipeline")


@programs_bp.get("/programs/<int:pid>/recon/pipeline/<run_id>/state")
@login_required
def pipeline_state(pid, run_id):
    from ..recon_pipeline import load_state
    program = Program.query.get_or_404(pid)
    ReconJob.query.filter_by(program_id=pid, run_id=run_id, resumable=True).first_or_404()
    return jsonify(load_state(_ui_pipeline_path(program, run_id)))


@programs_bp.post("/programs/<int:pid>/recon/cve-lookup")
@login_required
def recon_cve_lookup(pid):
    # Session-authed twin of api.recon_cve_lookup (dev-key gated) for the
    # Reconnaissance tab's "Check CVEs" button — same underlying lookup, no
    # DEV_KEY exposed to the browser.
    from .. import cve_lookup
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


# ── Recon: Add ────────────────────────────────────────────────────────────────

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
    return redirect(url_for("programs.detail", pid=pid) + "#recon")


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


@programs_bp.route("/hypotheses/<int:hid>/promote", methods=["POST"])
@login_required
def promote_hypothesis(hid):
    from ..evaluation import hypothesis_promotion_problem

    hypothesis = Hypothesis.query.get_or_404(hid)
    problem = hypothesis_promotion_problem(hypothesis)
    if problem:
        flash(problem["error"]["message"], "error")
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
        description=request.form.get("description", ""),
        poc=request.form.get("poc", ""),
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
        db.session.commit()
        flash("Endpoint added ✓", "success")
    return redirect(url_for("programs.detail", pid=asset.program_id) + "#assets")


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
        return redirect(url_for("programs.detail", pid=r.program_id) + "#recon")
    return render_template("recon/form.html",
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
    return redirect(url_for("programs.detail", pid=pid) + "#recon")
