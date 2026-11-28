"""Flask background-thread adapter for the deterministic pipeline engine."""

import json
import os
from pathlib import Path
import time

from flask import current_app

from sqlalchemy.exc import IntegrityError, OperationalError

from app import db
from app.cwe_mapping import map_cwe
from app.models import Asset, Program, PipelineJob, Observation

from .checkpoint import OUTPUT_FILES, _run_dir, _sha256_file, create_run, create_scope_runs, execute_run, load_state, scope_entries, scope_excludes
from .checkpoint.state import ScopeGuard, _read_snapshot


def _sqlite_busy(exc: OperationalError) -> bool:
    return any(text in str(exc.orig).lower() for text in ("database is locked", "database table is locked"))


def _retry_busy(action):
    for attempt in range(15):
        try:
            return action()
        except OperationalError as exc:
            db.session.rollback()
            if not _sqlite_busy(exc) or attempt == 14:
                raise
            time.sleep(min(0.15 * (1.4 ** attempt), 2.0))


def sync_cve_observations(program: Program, workspace: Path) -> int:
    """Back every live host's CVE candidates in recon/dossier.json with an Observation, so a hunter
    sees "this asset has CVE-X, try exploit" in the work queue instead of it living only in a JSON
    file nobody re-reads. Idempotent via the (program_id, idempotency_key) unique index — reruns
    only add CVEs genuinely new to this program, never duplicate existing ones.
    """
    try:
        entries = json.loads((workspace / "recon" / "dossier.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    wanted: dict[str, tuple[str, dict]] = {}
    for entry in entries:
        if not entry.get("live"):
            continue
        for c in entry.get("cves") or []:
            wanted[f"cve:{entry['host']}:{c['cve']}"] = (entry["host"], c)
    if not wanted:
        return 0
    existing = {
        row.idempotency_key
        for row in Observation.query.filter_by(program_id=program.id)
        .filter(Observation.idempotency_key.in_(list(wanted)))
        .with_entities(Observation.idempotency_key)
    }
    created = 0
    for key, (host, c) in wanted.items():
        if key in existing:
            continue
        score = c.get("score") or 0.0
        priority = "hot" if score >= 9 else ("warm" if score >= 7 else "cold")
        bits = [f"{c['product']} {c['version']}".strip(), f"CVSS {score:g} ({c.get('severity') or 'UNKNOWN'})"]
        if c.get("verified"):
            bits.append("nuclei-confirmed")
        if c.get("cwe"):
            bits.append(c["cwe"])
            enrichment = map_cwe(c["cwe"])
            if enrichment:
                bits.append(f"{enrichment['owasp']} / {enrichment['mitre']} / {enrichment['kill_chain_stage']}")
        if c.get("nvd_url"):
            bits.append(c["nvd_url"])
        if c.get("poc_url"):
            bits.append(f"PoC: {c['poc_url']}")
        db.session.add(Observation(
            program_id=program.id,
            title=f"{c['cve']} candidate on {host}",
            summary=f"Version-matched CVE from recon; not yet attempted.",
            category="recon",
            agent="cve_match",
            source_tool="cve_match",
            confidence="high" if c.get("verified") else "medium",
            priority=priority,
            rationale=" · ".join(bits),
            idempotency_key=key,
        ))
        created += 1
    if created:
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()  # a concurrent run already inserted one of these; not an error
    return created


def delta_hosts(program: Program, state_path: Path, state: dict) -> list[str]:
    """In-scope hosts this run saw (historical URLs) but never liveness-checked, scanned, or targeted."""
    run_dir = _run_dir(state_path, state)
    def idents(name):
        path = run_dir / OUTPUT_FILES[name]
        rows = _read_snapshot(run_dir, OUTPUT_FILES[name]) if path.exists() else []
        return {r["identifier"].lower() for r in rows if isinstance(r, dict) and r.get("identifier")}

    fresh, seen = idents("historical_urls"), idents("liveness")
    covered = {a.identifier.lower() for a in Asset.query.filter_by(program_id=program.id)} | {state["target"].lower()}
    for other in state_path.parent.glob("*.json"):
        try:
            covered.add(load_state(other)["target"].lower())
        except Exception:
            continue
    workspace = state_path.parents[2]
    guard = ScopeGuard(scope_entries(program.scope_in, workspace), scope_excludes(program.scope_out, workspace))
    hosts = sorted(h for h in fresh - seen - covered if guard.allows(h))
    return hosts[:int(os.environ.get("BB_AUTO_SCAN_DELTA_BATCH", "25"))]


def spawn_delta_runs(program: Program, state_path: Path, triggered_by: str = "auto-delta") -> list[int]:
    """Start a run per newly found in-scope host (kill switch BB_AUTO_SCAN_DELTA=0). Never raises."""
    if os.environ.get("BB_AUTO_SCAN_DELTA") == "0":
        return []
    spawned = []
    try:
        from .queue import enqueue_job

        state = load_state(state_path)
        workspace = state_path.parents[2]
        entries = scope_entries(program.scope_in, workspace)
        exclude = scope_excludes(program.scope_out, workspace)
        for host in delta_hosts(program, state_path, state):
            path, child, _ = create_run(workspace, program.id, host, entries, exclude=exclude)
            job = PipelineJob.query.filter_by(program_id=program.id, run_id=child["run_id"]).first()
            if job is None:
                job = PipelineJob(program_id=program.id, status=child["status"], triggered_by=triggered_by, run_id=child["run_id"],
                                  stage=child.get("stage_order", ["discovery"])[0], resumable=True, state_seq=child["state_seq"])
                db.session.add(job)
                db.session.commit()
            enqueue_job(job)
            spawned.append(job.id)
    except Exception:
        db.session.rollback()
        current_app.logger.exception("auto-delta spawn failed program=%s", program.id)
    return spawned


def prepare_pipeline_jobs(program: Program, triggered_by: str, workflow: list[dict] | None = None, *, force_new: bool = False, selected_tool: str | None = None):
    """Create/attach every scope-derived run and its durable portal job."""
    from app.workspaces import ensure_program_workspace

    from .recon.sync import ensure_agent_mirrors

    ensure_agent_mirrors(program)
    prepared = []
    workspace = ensure_program_workspace(program)
    for state_path, state, created in create_scope_runs(
        workspace, program.id, program.scope_in, workflow, force_new=force_new, selected_tool=selected_tool,
        exclude=scope_excludes(program.scope_out, workspace),
    ):
        job = PipelineJob.query.filter_by(program_id=program.id, run_id=state["run_id"]).first()
        if job is None:
            job = PipelineJob(
                program_id=program.id, status=state["status"], triggered_by=triggered_by,
                run_id=state["run_id"], stage=state.get("stage_order", ["discovery"])[0], resumable=True, state_seq=state["state_seq"],
            )
            db.session.add(job)
            try:
                # ponytail: a concurrent duplicate start request can insert the
                # same run_id first; re-query and attach instead of erroring.
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                job = PipelineJob.query.filter_by(program_id=program.id, run_id=state["run_id"]).first()
        prepared.append((job, state_path, state, created))
    db.session.commit()
    return prepared


def run_pipeline_job(app, job_id: int, state_path: str) -> None:
    with app.app_context():
        job = db.session.get(PipelineJob, job_id)
        if job is None:
            return
        program = db.session.get(Program, job.program_id)
        path = Path(state_path)
        from .recon.sync import merge_tech, push_pipeline, write_agent_mirror
        selected_tool = None
        sync_deferred = False
        last_push = 0.0

        def on_progress(stage, event):
            nonlocal sync_deferred, last_push
            # push_pipeline is cursor-based and idempotent, so firing it on
            # every commit (not just materialize) is what makes the portal
            # DB update in real time without a manual `bb recon sync`.
            if event == "commit" and time.monotonic() - last_push < 5:
                sync_deferred = True  # at most one DB sync per 5 s per run; the next materialize/finish catches up
            elif stage in {"discovery", "liveness", "historical_urls", "js_secret_mining", "misconfig_scan"} and selected_tool != "dnsx":
                try:
                    _retry_busy(lambda: push_pipeline(program, path))
                    last_push = time.monotonic()
                    sync_deferred = False
                except OperationalError as exc:
                    if not _sqlite_busy(exc):
                        raise
                    sync_deferred = True
                    app.logger.warning("Pipeline portal sync deferred after SQLite contention job=%s", job_id)
            if event == "materialize" and stage in {"discovery", "liveness", "historical_urls", "js_secret_mining", "misconfig_scan"} and selected_tool != "dnsx":
                write_agent_mirror(program, path, stage)
            if event == "materialize":
                try:  # TXT outputs under recon/<folder>/ and the report; derived views, never fail a run over them
                    from app.workspaces import ensure_program_workspace

                    from .recon import txt_outputs
                    txt_outputs.write(ensure_program_workspace(program), stage)
                    if stage == "tech_fingerprint":
                        _retry_busy(lambda: merge_tech(program, path))
                except Exception:
                    app.logger.exception("txt outputs failed job=%s stage=%s", job_id, stage)
            if event == "materialize" and stage in {"liveness", "tech_fingerprint", "cve_match", "cve_verify", "port_scan"}:
                try:
                    refresh_dossier()
                except Exception:  # the dossier is a derived view; never fail a run over it
                    app.logger.exception("dossier refresh failed job=%s", job_id)

        def refresh_dossier():
            from app.utils import notify_event_async
            from app.workspaces import ensure_program_workspace

            from .recon import dossier

            workspace = ensure_program_workspace(program)
            changes = dossier.write(workspace)
            summary = "; ".join(f"{key}: {len(value)}" for key, value in changes.items() if value)
            if summary:
                notify_event_async("recon.changes", {"title": f"Recon changes · {program.name}", "message": summary, "program": program.name})
            try:
                sync_cve_observations(program, workspace)
            except Exception:  # an Observation backlog is a bonus, never a reason to fail the run
                app.logger.exception("CVE observation sync failed job=%s", job_id)

        failure = returned = None
        try:
            selected_tool = load_state(path).get("selected_tool")
            state = execute_run(path, scope_entries(program.scope_in, path.parents[2]),
                                current_excludes=scope_excludes(program.scope_out, path.parents[2]), auto_wait=True, on_progress=on_progress)
            if state.get("attached"):
                return  # another process owns this run's lease: this child did nothing and must not touch the row
            if sync_deferred:
                try:
                    _retry_busy(lambda: push_pipeline(program, path))
                except OperationalError as exc:
                    if not _sqlite_busy(exc):
                        raise
                    app.logger.warning("Pipeline portal sync still busy job=%s; run can be resynced", job_id)
            status, returned = state["status"], state
        except Exception as exc:
            db.session.rollback()
            from .checkpoint.state import mutate_state
            failure = f"Pipeline orchestration failed: {exc}"
            try:
                def fail_unless_killed(state):
                    if state["status"] != "killed":
                        state.update(status="failed", lease_owner=None)
                        # Record the reason on the stage that was executing too, so the
                        # pipeline panel shows a blocker instead of a silent failure.
                        for detail in state["stages"].values():
                            if detail.get("status") == "running":
                                detail.setdefault("errors", []).append({"warning": failure, "recoverable": True})
                mutate_state(path, fail_unless_killed)
            except (OSError, ValueError, RuntimeError):
                pass
            status = "failed"
        if status == "pending":
            return  # executor interrupted by a signal from outside the control plane: leave the row `running` so the worker counts a crash and requeues

        def save_job():
            """Mirror the manifest (the truth) onto the row. A manifest that is `pending` means a resume landed while this
            process was finishing: that run is queued, and writing our older outcome would orphan it (DB paused, state pending)."""
            from .control import sync_job

            current = db.session.get(PipelineJob, job_id)
            db.session.refresh(current)
            try:
                latest = load_state(path)
            except Exception:  # manifest unreadable: record the outcome we know
                current.status, current.error = status, failure
                db.session.commit()
                return
            if returned is not None and latest["state_seq"] == returned["state_seq"]:
                latest = returned  # nothing wrote the manifest since the executor returned
            elif latest["status"] == "pending":
                return
            sync_job(current, latest)
            current.state_sha256 = _sha256_file(path)
            if failure and latest["status"] == "failed":
                current.error = failure
            db.session.commit()
            again = load_state(path)
            if again["state_seq"] != latest["state_seq"] and again["status"] == "pending" and current.status != "queued":  # a resume slipped in between our read and write
                current.status = "queued"
                db.session.commit()

        _retry_busy(save_job)
        if status in {"completed", "completed_with_errors"}:
            spawn_delta_runs(program, path)
