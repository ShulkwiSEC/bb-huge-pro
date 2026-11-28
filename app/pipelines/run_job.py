"""Run ONE queued pipeline in its own low-priority process (spawned by worker.py): `python -m app.pipelines.run_job <job_id>`."""

from __future__ import annotations

import os
import sys


def main(argv: list[str]) -> int:
    os.environ["BB_WORKER_CHILD"] = "1"  # create_app skips the portal-only start-up work (workspace sync, recovery, scheduler)
    from app import create_app
    from app.models import PipelineJob
    from app.workspaces import ensure_program_workspace

    from .background import run_pipeline_job
    from .checkpoint.state import _TERMINATED, install_term_handler

    job_id = int(argv[1])
    app = create_app()
    with app.app_context():
        from app import db

        job = db.session.get(PipelineJob, job_id)
        if job is None:
            return 2
        path = ensure_program_workspace(job.program) / "pipelines" / ".state" / f"{job.run_id}.json"
    install_term_handler()  # SIGTERM = "stop now": check_stop() raises OperatorStop, every `finally` reaps the tool children
    run_pipeline_job(app, job_id, str(path))
    return 1 if _TERMINATED.is_set() else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
