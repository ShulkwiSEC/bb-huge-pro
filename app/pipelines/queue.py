"""Scan queue: the portal only ever *queues* pipelines; a separate worker process runs them.

Why: a scan is hours of subprocesses, big JSON files and DB syncs. Run inside the web process (4 waitress threads, one GIL)
it makes the portal slow however politely it is written. So the portal's only job is `enqueue()`: flip the job to `queued`
and make sure the worker is alive. See worker.py (supervisor) and run_job.py (one pipeline, one low-priority process).
"""

from __future__ import annotations

import fcntl
import os
import subprocess
import sys
from pathlib import Path

from .resources import INSTANCE, REPO_ROOT

LOCK_PATH = INSTANCE / "pipeline-worker.lock"
LOG_DIR = INSTANCE / "pipeline-logs"
ROOT = REPO_ROOT
MAX_ATTEMPTS = 2  # a run whose process dies (OOM...) is requeued once, then parked as paused for a human


def enqueue(job_id: int) -> bool:
    """Mark a job queued (inside an app context) and wake the worker. Returns False if it was already queued/running."""
    from app import db
    from app.models import PipelineJob

    job = db.session.get(PipelineJob, job_id)
    if job is None or job.status in {"queued", "running"}:
        return False
    job.status, job.error = "queued", None
    db.session.commit()
    ensure_worker()
    return True


def enqueue_job(job) -> bool:
    return enqueue(job.id)


def worker_running() -> bool:
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_PATH.open("a+") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(handle, fcntl.LOCK_UN)
        return False


def ensure_worker() -> bool:
    """Start the worker if nobody holds its lock (a systemd-managed worker also counts). No-op in tests."""
    from flask import current_app

    if os.environ.get("BB_NO_WORKER") == "1" or current_app.testing or worker_running():
        return False
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log = (LOG_DIR / "worker.log").open("ab")
    subprocess.Popen(
        [sys.executable, "-m", "app.pipelines.worker"], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
        start_new_session=True, preexec_fn=lambda: os.nice(10), env={**os.environ, "BB_WORKER_CHILD": "1", "PYTHONDONTWRITEBYTECODE": "1"},
    )
    return True


def attempts(job) -> int:
    summary = job.summary or ""
    return int(summary.split("attempts=")[1].split()[0]) if "attempts=" in summary else 0


def queue_position(job_id: int) -> int:
    """1 = next to run."""
    from app.models import PipelineJob

    return PipelineJob.query.filter(PipelineJob.status == "queued", PipelineJob.id <= job_id).count()


def requeue_orphans(app) -> int:
    """Runs marked running/waiting whose process is gone (restart, OOM kill) go back in the queue, at most MAX_ATTEMPTS times."""
    import socket

    from app import db
    from app.models import PipelineJob
    from app.workspaces import ensure_program_workspace

    from .checkpoint import load_state, mutate_state

    fixed = 0
    with app.app_context():
        for job in PipelineJob.query.filter(PipelineJob.resumable.is_(True), PipelineJob.status.in_({"running", "pending", "waiting_rate_limit"})).all():
            try:
                path = ensure_program_workspace(job.program) / "pipelines" / ".state" / f"{job.run_id}.json"
                state = load_state(path)
            except Exception as exc:  # state gone/unreadable or the workspace cannot be prepared: park it for a human
                job.status, job.error = "paused", f"Scan cannot resume ({exc}); press Run to continue"
                fixed += 1
                continue
            lease = state.get("lease_owner") or {}
            if lease_alive(lease):
                continue  # still running somewhere
            if state["status"] in {"running", "pending", "waiting_rate_limit"}:
                mutate_state(path, lambda s: s.update(status="pending", lease_owner=None, pause_requested=False))
            if attempts(job) >= MAX_ATTEMPTS:
                job.status, job.error = "paused", "Stopped twice unexpectedly; press Run to continue"
            else:
                job.status, job.error = "queued", None
                job.summary = f"attempts={attempts(job) + 1}"
            fixed += 1
        db.session.commit()
    return fixed


def _pid_alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
    except (OSError, TypeError, ValueError):
        return False
    return True


def lease_alive(lease) -> bool:
    """True only if the lease's owner process is still running on this host.

    A bare pid check is fooled by pid reuse after a force-quit/reboot: some unrelated process now owns that pid, so a dead
    scan looks "still scanning" and cannot be killed. A process started after the lease was taken cannot be its owner.
    """
    import socket
    from datetime import datetime

    lease = lease or {}
    if not lease or lease.get("host") != socket.gethostname() or not _pid_alive(lease.get("pid")):
        return False
    try:
        taken = datetime.fromisoformat(lease["started_at"].replace("Z", "+00:00")).timestamp()
        return os.stat(f"/proc/{int(lease['pid'])}").st_mtime <= taken + 5  # /proc/<pid> mtime ~ process start; 5s slack
    except (KeyError, AttributeError, ValueError, OSError):
        return True  # no timestamp / no /proc: fall back to the plain pid check


def recover_and_kick(app) -> int:
    """Portal start-up: requeue orphans, and make sure queued work has a worker."""
    from app.models import PipelineJob

    from datetime import datetime, timezone

    from app import db

    fixed = requeue_orphans(app)
    with app.app_context():
        # Automatic-scripts jobs (no run_id) run as a thread inside this web process: at start-up none can be alive.
        for job in PipelineJob.query.filter_by(status="running", run_id=None).all():
            job.status, job.error, job.finished_at = "failed", "Portal stopped while this was running; press Restart to run again", datetime.now(timezone.utc)
            fixed += 1
        db.session.commit()
        if PipelineJob.query.filter_by(status="queued").first() is not None:
            ensure_worker()
    return fixed


def watch_worker(app, interval: float = 30.0) -> None:
    """Keep a supervisor alive for as long as work is queued.

    The worker is a separate process and can die (e.g. a transient SQLite lock). Queued scans must not
    wait for a portal restart to notice: a lightweight thread re-checks the flock and restarts it.
    """
    import threading
    import time as _time

    if os.environ.get("BB_NO_WORKER") == "1" or app.testing:
        return

    def _loop() -> None:
        while True:
            try:
                with app.app_context():
                    from app.models import PipelineJob

                    if PipelineJob.query.filter_by(status="queued").first() is not None:
                        ensure_worker()
            except Exception:
                app.logger.exception("scan worker watchdog check failed")
            _time.sleep(interval)

    threading.Thread(target=_loop, daemon=True, name="bb-worker-watchdog").start()
