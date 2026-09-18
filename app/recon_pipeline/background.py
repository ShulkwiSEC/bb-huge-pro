"""Flask background-thread adapter for the deterministic pipeline engine."""

from datetime import datetime, timezone
from pathlib import Path

from app import db
from app.models import Program, ReconJob

from .checkpoint import _sha256_file, execute_run, load_state, parse_scope_entries


def run_pipeline_job(app, job_id: int, state_path: str) -> None:
    with app.app_context():
        job = db.session.get(ReconJob, job_id)
        if job is None:
            return
        program = db.session.get(Program, job.program_id)
        try:
            state = execute_run(Path(state_path), parse_scope_entries(program.scope_in))
            active = next(
                (name for name, detail in state["stages"].items() if detail["status"] not in {"completed", "completed_with_errors", "failed"}),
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
            if state["status"] in {"completed", "completed_with_errors", "failed"}:
                job.finished_at = datetime.now(timezone.utc)
        except Exception as exc:
            db.session.rollback()
            job = db.session.get(ReconJob, job_id)
            job.status = "failed"
            job.error = f"Pipeline orchestration failed: {exc}"
            job.finished_at = datetime.now(timezone.utc)
        db.session.commit()
