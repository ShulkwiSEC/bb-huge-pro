"""Opt-in autopilot (BB_AUTORECON=1): re-run recon for programs on a schedule (it only queues; the worker runs).

Off by default. Safe by construction: it only calls the same entry points as the
UI button, so scope freezing, resumability and the program-policy gate on active
stages all still apply. BB_AUTORECON_INTERVAL_HOURS (default 24) sets the cadence;
programs never run before are only started when BB_AUTORECON_NEW=1.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta, timezone

POLL_SECONDS = 300
LIVE_STATES = {"running", "pending", "waiting_rate_limit", "queued"}


def start(app) -> threading.Thread | None:
    if os.environ.get("BB_AUTORECON") != "1" or app.testing:
        return None
    hours = float(os.environ.get("BB_AUTORECON_INTERVAL_HOURS", "24"))
    thread = threading.Thread(target=_loop, args=(app, hours), daemon=True, name="bb-autorecon")
    thread.start()
    return thread


def _loop(app, hours: float) -> None:
    time.sleep(20)  # let startup migrations finish
    while True:
        try:
            with app.app_context():
                tick(app, hours)
        except Exception:
            app.logger.exception("autorecon tick failed")
        time.sleep(POLL_SECONDS)


def _launch(app, job, state_path) -> None:
    from .queue import enqueue_job

    enqueue_job(job)


def tick(app, hours: float) -> int:
    """One scheduling pass; returns how many pipelines it queued. (Interrupted runs are requeued by pipelines.queue.)"""
    from app.models import PipelineJob, Program

    from .background import prepare_pipeline_jobs

    launched = 0
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=hours)
    for program in Program.query.filter_by(active=True).all():
        if not (program.scope_in or "").strip():
            continue
        jobs = PipelineJob.query.filter_by(program_id=program.id, resumable=True).all()
        if any(job.status in LIVE_STATES for job in jobs):
            continue
        if not jobs and os.environ.get("BB_AUTORECON_NEW") != "1":
            continue  # never auto-start a program nobody has run yet unless explicitly asked
        last = max((job.finished_at or job.started_at for job in jobs if job.finished_at or job.started_at), default=None)
        if last is not None and last > cutoff:
            continue
        try:
            prepared = prepare_pipeline_jobs(program, "scheduler", force_new=True)
        except (ValueError, RuntimeError) as exc:  # e.g. scope has no usable domain
            app.logger.info("autorecon skipped %s: %s", program.workspace_slug, exc)
            continue
        for job, state_path, _, _ in prepared:
            _launch(app, job, state_path)
            launched += 1
    return launched
