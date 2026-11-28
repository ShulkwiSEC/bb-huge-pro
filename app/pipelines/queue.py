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
    if job is None or job.status == "queued" or (job.status == "running" and not _orphaned(job)):
        return False
    job.status, job.error = "queued", None
    db.session.commit()
    ensure_worker()
    return True


def _orphaned(job) -> bool:
    """DB says running but the manifest has no live owner and no child is booting: a dead run Run must not refuse to restart."""
    from .checkpoint import lease_alive, load_state

    try:
        state = load_state(job_state_path(job))
    except Exception:
        return False
    return not lease_alive(state.get("lease_owner")) and not booting(state)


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
    """Crash count mirrored on the job row for display; the manifest's `crash_count` is the authority (reset on a committed unit)."""
    summary = job.summary or ""
    try:
        return int(summary.split("attempts=")[1].split()[0]) if "attempts=" in summary else 0
    except (IndexError, ValueError):
        return 0


def queue_position(job_id: int) -> int:
    """1 = next to run."""
    from app.models import PipelineJob

    return PipelineJob.query.filter(PipelineJob.status == "queued", PipelineJob.id <= job_id).count()


def job_state_path(job) -> Path:
    """The manifest of a job's run (current layout, else the legacy recon/.pipeline one)."""
    from app.workspaces import ensure_program_workspace

    workspace = ensure_program_workspace(job.program)
    current = workspace / "pipelines" / ".state" / f"{job.run_id}.json"
    legacy = workspace / "recon" / ".pipeline" / f"{job.run_id}.json"
    return legacy if not current.is_file() and legacy.is_file() else current


def booting(state: dict, grace: float = 90) -> bool:
    """The worker spawned a child for this run moments ago (manifest `spawned_at`) and it may not hold its lease yet."""
    from datetime import datetime, timezone

    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(state["spawned_at"].replace("Z", "+00:00"))).total_seconds() < grace
    except (KeyError, AttributeError, ValueError):
        return False


def requeue_orphans(app, *, tracked=frozenset()) -> int:
    """Start-up recovery (also adopts runs created but never queued)."""
    with app.app_context():
        return reconcile_jobs(tracked=tracked, include_pending=True)


def reconcile_jobs(*, tracked=frozenset(), include_pending: bool = False) -> int:
    """(inside an app context) Reconcile every run the DB calls running/waiting/pending with its manifest (the manifest is the truth).

    - owner alive (or still booting, or a worker child in `tracked`): left alone
    - manifest finished/parked/killed: the job row is brought in line (a lost final write, a resume racing it)
    - owner dead while the run was working: crash. The count lives in the manifest and resets when a unit commits; the first
      MAX_ATTEMPTS crashes requeue, the next parks the run for a human
    - waiting_rate_limit whose retry time has passed: woken (resumed and queued)
    """
    from datetime import datetime, timezone

    from app import db
    from app.models import PipelineJob

    from .checkpoint import control_run, lease_alive, load_state, mutate_state
    from .control import sync_job

    fixed = 0
    now = datetime.now(timezone.utc)
    for job in PipelineJob.query.filter(PipelineJob.resumable.is_(True), PipelineJob.status.in_({"running", "waiting_rate_limit", *(("pending",) if include_pending else ())})).all():
        if job.id in tracked:
            continue
        try:
            path = job_state_path(job)
            state = load_state(path)
        except Exception as exc:  # state gone/unreadable or the workspace cannot be prepared: park it for a human
            job.status, job.error = "paused", f"Scan cannot resume ({exc}); press Run to continue"
            fixed += 1
            continue
        if lease_alive(state.get("lease_owner")) or (job.status == "running" and state["status"] in {"pending", "running"} and booting(state)):
            continue  # still running somewhere
        status = state["status"]
        if status == "waiting_rate_limit":
            due = [unit["next_retry_at"] for detail in state["stages"].values() for unit in detail.get("units", []) if unit.get("status") == "waiting_rate_limit" and unit.get("next_retry_at")]
            if due and datetime.fromisoformat(min(due).replace("Z", "+00:00")) > now:
                sync_job(job, state)  # still waiting: show it as such
                continue
            try:
                control_run(path, "resume", actor="scheduler")
            except ValueError:
                continue
            job.status, job.error = "queued", None
            fixed += 1
            continue
        if status in {"completed", "completed_with_errors", "failed", "killed", "paused", "waiting_input", "blocked_scope", "blocked_drift"}:
            sync_job(job, state)  # the run already ended or parked; only the row lagged behind
            fixed += 1
            continue
        crashes = state.get("crash_count", 0)
        if state.get("kill_requested") or state.get("pause_requested"):  # the stop landed before the crash: honour it
            state = mutate_state(path, lambda s: s.update(status="killed" if s.get("kill_requested") else "paused", lease_owner=None))
            sync_job(job, state)
        elif crashes >= MAX_ATTEMPTS:
            mutate_state(path, lambda s: s.update(status="paused", lease_owner=None))
            job.status, job.error = "paused", "Stopped twice unexpectedly; press Run to continue"
        else:
            mutate_state(path, lambda s: s.update(status="pending", lease_owner=None, crash_count=crashes + 1))
            job.status, job.error, job.summary = "queued", None, f"attempts={crashes + 1}"
        fixed += 1
    db.session.commit()
    return fixed


def lease_alive(lease) -> bool:
    """True only if the lease's owner is still that same process on this host (pid reuse cannot fake it)."""
    from .checkpoint.state import lease_alive as alive

    return alive(lease)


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
        if PipelineJob.query.filter(PipelineJob.status.in_({"queued", "waiting_rate_limit"})).first() is not None:
            ensure_worker()  # a waiting_rate_limit run needs a live worker to be woken when its retry time passes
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

                    if PipelineJob.query.filter(PipelineJob.status.in_({"queued", "waiting_rate_limit"})).first() is not None:
                        ensure_worker()
            except Exception:
                app.logger.exception("scan worker watchdog check failed")
            _time.sleep(interval)

    threading.Thread(target=_loop, daemon=True, name="bb-worker-watchdog").start()
