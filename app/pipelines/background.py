"""Flask background-thread adapter for the deterministic pipeline engine."""

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.exc import IntegrityError

from app import db
from app.models import Program, PipelineJob

from .checkpoint import _sha256_file, create_scope_runs, execute_run, load_state, scope_entries


def prepare_pipeline_jobs(program: Program, triggered_by: str, workflow: list[dict] | None = None, *, force_new: bool = False, selected_tool: str | None = None):
    """Create/attach every scope-derived run and its durable portal job."""
    from app.workspaces import ensure_program_workspace

    from .recon.sync import ensure_agent_mirrors

    ensure_agent_mirrors(program)
    prepared = []
    for state_path, state, created in create_scope_runs(
        ensure_program_workspace(program), program.id, program.scope_in, workflow, force_new=force_new, selected_tool=selected_tool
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
        from .recon.sync import push_pipeline, write_agent_mirror
        selected_tool = None

        def on_progress(stage, event):
            # push_pipeline is cursor-based and idempotent, so firing it on
            # every commit (not just materialize) is what makes the portal
            # DB update in real time without a manual `bb recon sync`.
            if stage in {"discovery", "liveness", "historical_urls", "js_secret_mining", "misconfig_scan"} and selected_tool != "dnsx":
                push_pipeline(program, path)
            if event == "materialize" and stage in {"discovery", "liveness", "historical_urls", "js_secret_mining", "misconfig_scan"} and selected_tool != "dnsx":
                write_agent_mirror(program, path, stage)

        try:
            selected_tool = load_state(path).get("selected_tool")
            state = execute_run(path, scope_entries(program.scope_in, path.parents[2]), on_progress=on_progress)
            active = next(
                (name for name, detail in state["stages"].items() if detail["status"] not in {"completed", "completed_with_errors", "failed", "skipped"}),
                None,
            )
            job.status = state["status"]
            job.stage = active or "completed"
            job.state_seq = state["state_seq"]
            job.state_sha256 = _sha256_file(Path(state_path))
            job.error = next(
                (detail.get("error") for detail in state["stages"].values() if detail.get("error")),
                None,
            )
            if state["status"] in {"completed", "completed_with_errors", "failed", "killed"}:
                job.finished_at = datetime.now(timezone.utc)
        except Exception as exc:
            db.session.rollback()
            job = db.session.get(PipelineJob, job_id)
            from .checkpoint.state import mutate_state
            try:
                def fail_unless_killed(state):
                    if state["status"] != "killed":
                        state.update(status="failed", lease_owner=None)
                state = mutate_state(path, fail_unless_killed)
            except (OSError, ValueError, RuntimeError):
                state = None
            job.status = "killed" if state and state["status"] == "killed" else "failed"
            job.error = f"Pipeline orchestration failed: {exc}"
            job.finished_at = datetime.now(timezone.utc)
        db.session.commit()
