"""Scan worker: `python -m app.pipelines.worker`. One supervisor, many low-priority one-pipeline processes.

Loop (every 3 s): reap finished children, then start queued jobs while (a) fewer than BB_SCAN_MAX_RUNS are running and
(b) the machine has headroom (load and free RAM, see resources.py). Jobs are taken fairly across programs. The worker holds
an flock, so a second copy exits at once; it also exits after BB_WORKER_IDLE_EXIT seconds with nothing to do (the portal
restarts it on demand; set 0 under systemd to keep it up). Children are detached, so restarting the worker never kills a scan.
"""

from __future__ import annotations

import fcntl
import os
import signal
import socket
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from . import queue
from .resources import headroom_ok, max_runs

POLL = 3
SPAWN_GRACE = 90  # seconds a freshly spawned child may take to take its lease before we call it lost
IDLE_EXIT = float(os.environ.get("BB_WORKER_IDLE_EXIT", "600"))


class Worker:
    def __init__(self, app):
        self.app = app
        self.children: dict[int, tuple[subprocess.Popen, float]] = {}
        self.stop = False

    # -- helpers ---------------------------------------------------------------------------------------------------
    def _lease_alive(self, job) -> bool:
        from app.workspaces import ensure_program_workspace

        from .checkpoint import load_state

        try:
            state = load_state(ensure_program_workspace(job.program) / "pipelines" / ".state" / f"{job.run_id}.json")
        except Exception:
            return False
        lease = state.get("lease_owner") or {}
        return bool(lease) and lease.get("host") == socket.gethostname() and queue._pid_alive(lease.get("pid"))

    def _alive(self, job) -> bool:
        child = self.children.get(job.id)
        if child is not None:
            return child[0].poll() is None
        return self._lease_alive(job)

    def _running(self) -> list:
        from app.models import PipelineJob

        return [job for job in PipelineJob.query.filter_by(status="running").all() if self._alive(job)]

    # -- main steps -------------------------------------------------------------------------------------------------
    def reap(self) -> None:
        from app import db
        from app.models import PipelineJob

        for job_id, (process, _) in list(self.children.items()):
            code = process.poll()
            if code is None:
                continue
            del self.children[job_id]
            job = db.session.get(PipelineJob, job_id)
            if job is not None and job.status == "running":  # the child died without recording a result (OOM, kill -9...)
                if queue.attempts(job) >= queue.MAX_ATTEMPTS:
                    job.status, job.error = "paused", f"Scan process exited unexpectedly (code {code}); press Run to continue"
                else:
                    job.status, job.error, job.summary = "queued", None, f"attempts={queue.attempts(job) + 1}"
                db.session.commit()

    def next_job(self, running: list):
        """Oldest queued job of the program that has the fewest runs going, so one big program cannot hog every slot."""
        from app.models import PipelineJob

        busy = Counter(job.program_id for job in running)
        queued = PipelineJob.query.filter_by(status="queued").order_by(PipelineJob.id).all()
        return min(queued, key=lambda job: (busy[job.program_id], job.id), default=None)

    def spawn(self, job) -> None:
        from app import db

        queue.LOG_DIR.mkdir(parents=True, exist_ok=True)
        job.status, job.error = "running", None
        db.session.commit()
        log = (queue.LOG_DIR / f"job-{job.id}.log").open("ab")
        process = subprocess.Popen(
            [sys.executable, "-m", "app.pipelines.run_job", str(job.id)], cwd=queue.ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True, preexec_fn=lambda: os.nice(15), env={**os.environ, "BB_WORKER_CHILD": "1", "PYTHONDONTWRITEBYTECODE": "1"},
        )
        subprocess.run(["ionice", "-c", "3", "-p", str(process.pid)], capture_output=True, check=False)  # disk: only when nobody else wants it
        self.children[job.id] = (process, time.monotonic())

    def start_more(self) -> bool:
        """Start queued jobs while there is a free run slot and the machine has room. Returns whether any work exists."""
        from app.models import PipelineJob

        running = self._running()
        for job in list(PipelineJob.query.filter_by(status="running").all()):  # a just-spawned child has no lease yet
            started = self.children.get(job.id)
            if started and job not in running and time.monotonic() - started[1] < SPAWN_GRACE:
                running.append(job)
        while len(running) < max_runs() and headroom_ok():
            job = self.next_job(running)
            if job is None:
                break
            self.spawn(job)
            running.append(job)
        return bool(running) or PipelineJob.query.filter_by(status="queued").first() is not None

    def run(self) -> None:
        signal.signal(signal.SIGTERM, lambda *_: setattr(self, "stop", True))
        idle_since = None
        queue.requeue_orphans(self.app)
        while not self.stop:
            with self.app.app_context():
                self.reap()
                busy = self.start_more()
                from app import db

                db.session.remove()  # never hold a SQLite snapshot between polls
            idle_since = None if busy or self.children else (idle_since or time.monotonic())
            if IDLE_EXIT and idle_since and time.monotonic() - idle_since > IDLE_EXIT:
                break
            time.sleep(POLL)


def main() -> int:
    os.environ["BB_WORKER_CHILD"] = "1"
    queue.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock = queue.LOCK_PATH.open("a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return 0  # another worker already runs
    from app import create_app

    Worker(create_app()).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
