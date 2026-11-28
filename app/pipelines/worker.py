"""Scan worker: `python -m app.pipelines.worker`. One supervisor, many low-priority one-pipeline processes.

Loop (every 3 s): reap finished children, then start queued jobs — every queued job starts on the next pass, no run cap, a
scan runs as soon as the operator asks; heavy tools still wait for a free heavy slot and machine headroom inside the run
itself, and children are niced/ioniced. Jobs are taken fairly across programs. The worker holds
an flock, so a second copy exits at once; it also exits after BB_WORKER_IDLE_EXIT seconds with nothing to do (the portal
restarts it on demand; set 0 under systemd to keep it up). Children are detached, so restarting the worker never kills a scan.
"""

from __future__ import annotations

import fcntl
import os
import signal
import subprocess
import sys
import time
from collections import Counter

from . import queue

POLL = 3
SPAWN_GRACE = 90  # seconds a freshly spawned child may take to take its lease before we call it lost
PAUSE_GRACE = 60  # seconds a child of a paused job gets to park itself before the worker ends it
IDLE_EXIT = float(os.environ.get("BB_WORKER_IDLE_EXIT", "600"))
# Child processes are memory-safe concurrency, not a portal queue: every queued job still starts on the
# next pass unless this many scans are already in flight. 400 simultaneous interpreters OOM the box.
MAX_CHILDREN = max(2, int(os.environ.get("BB_SCAN_PARALLEL", "0")) or min(8, (os.cpu_count() or 2) // 2))


class Worker:
    def __init__(self, app):
        self.app = app
        self.children: dict[int, tuple[subprocess.Popen, float]] = {}
        self.paused_since: dict[int, float] = {}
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
        return queue.lease_alive(lease)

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
        """Collect finished children, enforce kill on live ones, then reconcile every job the DB calls running/waiting."""
        from app import db
        from app.models import PipelineJob

        for job_id, (process, _) in list(self.children.items()):
            job = db.session.get(PipelineJob, job_id)
            code = process.poll()
            if code is None:
                self._enforce_stop(job, process)
                continue
            del self.children[job_id]
            self._after_exit(job, code)
        queue.reconcile_jobs(tracked=set(self.children))  # orphans of an earlier worker, lost final writes, due retries: every pass

    def _enforce_stop(self, job, process) -> None:
        """Safety net behind control.py: a child whose job was killed must not survive; a paused one gets a grace to park itself."""
        from .checkpoint import load_state, terminate_run_processes

        if job is None or job.status not in {"killed", "paused"}:
            self.paused_since.pop(job.id if job else None, None)
            return
        if job.status == "paused" and time.monotonic() - self.paused_since.setdefault(job.id, time.monotonic()) < PAUSE_GRACE:
            return
        try:
            terminate_run_processes(load_state(queue.job_state_path(job)))
        except Exception:
            pass
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def _after_exit(self, job, code: int) -> None:
        """A run_job child ended. Clean up its boot marker; a clean exit that left the run unfinished is parked, never looped."""
        from app import db

        from .checkpoint import lease_alive, load_state, mutate_state

        if job is None:
            return
        self.paused_since.pop(job.id, None)
        try:
            path = queue.job_state_path(job)
            state = mutate_state(path, lambda s: s.pop("spawned_at", None))
            if code == 0 and job.status == "running" and state["status"] in {"running", "pending"} and not lease_alive(state.get("lease_owner")):
                state = mutate_state(path, lambda s: s.update(status="paused", lease_owner=None))
                job.status, job.error = "paused", "Scan process exited without finishing; press Run to continue"
                db.session.commit()
        except Exception:  # state gone/unreadable: reconcile_jobs parks it for a human
            pass

    def next_job(self, running: list):
        """Oldest queued job of the program that has the fewest runs going, so one big program cannot hog every slot."""
        from app.models import PipelineJob

        busy = Counter(job.program_id for job in running)
        queued = PipelineJob.query.filter_by(status="queued").order_by(PipelineJob.id).all()
        return min(queued, key=lambda job: (busy[job.program_id], job.id), default=None)

    def spawn(self, job):
        """Start a child for a queued job. Returns False (and starts nothing) when the job was killed/paused after it was queued."""
        from app import db

        from .checkpoint import load_state, mutate_state
        from .checkpoint.state import _utcnow
        from .control import sync_job

        db.session.refresh(job)  # a kill/pause may have landed since next_job read this row
        if job.status != "queued":
            return False
        try:
            path = queue.job_state_path(job)
            state = mutate_state(path, lambda s: s.update(spawned_at=_utcnow())) if load_state(path)["status"] not in {"killed", "completed", "completed_with_errors", "failed"} else load_state(path)
        except Exception as exc:
            job.status, job.error = "paused", f"Scan cannot start ({exc}); press Run to continue"
            db.session.commit()
            return False
        if state["status"] in {"killed", "completed", "completed_with_errors", "failed", "paused"} or state.get("kill_requested") or state.get("pause_requested"):
            sync_job(job, state)  # the state file is the truth: never start what the operator stopped
            if state.get("kill_requested") and state["status"] != "killed":
                job.status = "killed"
            elif state.get("pause_requested") and state["status"] not in {"paused", "killed"}:
                job.status = "paused"
            db.session.commit()
            return False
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
        return True

    def start_more(self) -> bool:
        """Start queued jobs until the child cap or memory floor stops us. Returns whether any work exists."""
        from app.models import PipelineJob

        from .resources import mem_available_gb

        running = self._running()
        for job in list(PipelineJob.query.filter_by(status="running").all()):  # a just-spawned child has no lease yet
            started = self.children.get(job.id)
            if started and job not in running and time.monotonic() - started[1] < SPAWN_GRACE:
                running.append(job)
        while len(running) < MAX_CHILDREN:
            if self.children and mem_available_gb() < 1.5:
                break  # a box already swapping gains nothing from another interpreter
            job = self.next_job(running)
            if job is None:
                break
            if self.spawn(job) is not False:  # False = refused (killed/paused meanwhile); the job left the queue, pick the next
                running.append(job)
        return bool(running) or PipelineJob.query.filter(PipelineJob.status.in_({"queued", "waiting_rate_limit"})).first() is not None

    def run(self) -> None:
        signal.signal(signal.SIGTERM, lambda *_: setattr(self, "stop", True))
        idle_since = None
        try:
            queue.requeue_orphans(self.app)  # start-up: also adopts jobs a previous worker (or the portal) left half-way
        except Exception:  # a locked/odd state file must not keep the supervisor from starting
            self.app.logger.exception("orphan recovery failed; starting the loop anyway")
        while not self.stop:
            try:
                with self.app.app_context():
                    self.reap()
                    busy = self.start_more()
                    from app import db

                    db.session.remove()  # never hold a SQLite snapshot between polls
            except Exception:  # a transient "database is locked" must never kill the supervisor
                self.app.logger.exception("scan worker pass failed; retrying")
                try:
                    with self.app.app_context():
                        from app import db

                        db.session.rollback()
                        db.session.remove()
                except Exception:
                    pass
                busy, idle_since = True, None
                time.sleep(POLL)
                continue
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
