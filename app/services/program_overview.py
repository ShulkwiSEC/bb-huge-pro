"""Read-only per-program numbers for the programs list: attack surface, findings by severity, scan progress.

Everything is a handful of grouped queries (no per-program loop over rows); pipeline manifests are only
opened for programs that have a scan in flight, so the 20 s page poll stays cheap.
"""

from __future__ import annotations

import os
import socket
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import current_app
from sqlalchemy import case, func

from .. import db
from ..models import SEVERITIES, Asset, Endpoint, Finding, PipelineJob

HOST_KINDS = ("domain", "subdomain", "api_host")
NOT_A_REAL_FINDING = ("denied", "duplicate", "n/a")
ACTIVE = {"running", "pending", "waiting_rate_limit", "queued"}
STALE_AFTER = timedelta(days=14)  # a "paused" run nobody touched for two weeks is history, not a scan in flight
MAX_STATES_PER_PROGRAM = 12

STAGE_LABELS = {
    "discovery": "Subdomain discovery",
    "liveness": "DNS and HTTP probe",
    "port_scan": "Port scan",
    "tech_fingerprint": "Tech fingerprint",
    "cve_match": "CVE match",
    "historical_urls": "URL discovery",
    "dir_bruteforce": "Directory brute force",
    "js_discovery": "JS discovery",
    "js_secret_mining": "JS analysis",
    "param_mining": "Parameter mining",
    "cve_verify": "CVE verify",
    "misconfig_scan": "Vulnerability scan",
    "fuzz_bypass": "403 bypass probing",
    "takeover_scan": "Subdomain takeover", "asset_intel": "Asset intel (WAF, TLS, ASN)", "cloud_assets": "Cloud storage",
    "content_fuzz": "Content and vhost fuzzing", "source_leaks": "Exposed source and secrets", "api_discovery": "API discovery",
    "js_endpoints": "JS endpoints", "js_deep": "JS deep analysis", "static_files": "Sensitive static files", "vuln_probes": "Parameter probes", "change_monitor": "Change monitor",
}
_DONE = {"completed", "completed_with_errors"}


def _utc(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def _surface() -> dict[int, dict]:
    hosts = {
        pid: (total, int(live or 0))
        for pid, total, live in db.session.query(
            Asset.program_id, func.count(), func.sum(case((Asset.live.is_(True), 1), else_=0))
        ).filter(Asset.kind.in_(HOST_KINDS)).group_by(Asset.program_id)
    }
    endpoints = dict(
        db.session.query(Asset.program_id, func.count(Endpoint.id))
        .join(Endpoint, Endpoint.asset_id == Asset.id).group_by(Asset.program_id)
    )
    return {
        pid: {"hosts": hosts.get(pid, (0, 0))[0], "live": hosts.get(pid, (0, 0))[1], "endpoints": endpoints.get(pid, 0)}
        for pid in set(hosts) | set(endpoints)
    }


def _severities() -> dict[int, dict[str, int]]:
    out: dict[int, dict[str, int]] = defaultdict(lambda: dict.fromkeys(SEVERITIES, 0))
    for pid, severity, count in (
        db.session.query(Finding.program_id, Finding.severity, func.count())
        .filter(Finding.status.notin_(NOT_A_REAL_FINDING)).group_by(Finding.program_id, Finding.severity)
    ):
        out[pid][severity] = out[pid].get(severity, 0) + count
    return out


def _stage_state(statuses: list[str]) -> str:
    """One state for a stage across the program's runs (one run per scope target)."""
    if any(s in {"running", "waiting_rate_limit"} for s in statuses):
        return "running"
    if statuses and all(s in _DONE for s in statuses):
        return "done"
    if statuses and all(s == "skipped" for s in statuses):
        return "skipped"
    if any(s == "failed" for s in statuses):
        return "failed"
    if any(s in _DONE | {"skipped"} for s in statuses) and any(s == "pending" for s in statuses):
        return "running"  # some targets are through the stage, the others are about to start it
    return "pending"


def _alive_lease(state: dict) -> bool:
    """A lease naming a dead pid on this host is history, not a scan in flight. No lease = not started yet (the worker picks it up)."""
    from ..pipelines.queue import lease_alive

    lease = state.get("lease_owner") or {}
    return not lease or lease_alive(lease)


def _live_scan(program_slug: str, jobs: list, paused: bool, stages: tuple[str, ...]) -> dict | None:
    root = Path(current_app.config["PROGRAMS_ROOT"]) / program_slug / "pipelines" / ".state"
    from ..pipelines.checkpoint import load_state

    loaded: list[dict] = []
    for job in jobs[:MAX_STATES_PER_PROGRAM]:
        try:
            state = load_state(root / f"{job.run_id}.json")
        except Exception:  # manifest missing or mid-write: the other runs still tell the story
            continue
        loaded.append(state)
    if not paused:
        from ..pipelines.queue import worker_running

        worker_up = worker_running()  # a pending state with no lease is only alive if someone can take it

        def _in_flight(state: dict) -> bool:
            if state.get("status") not in {"pending", "running", "waiting_rate_limit"} or not _alive_lease(state):
                return False
            return bool(state.get("lease_owner")) or worker_up

        loaded = [state for state in loaded if _in_flight(state)]
        if not loaded:
            return None  # nothing is actually running: do not claim a scan is in flight
    per_stage: dict[str, list[str]] = defaultdict(list)
    for state in loaded:
        for name, detail in state["stages"].items():
            per_stage[name].append(detail["status"])
    segments = [{"stage": STAGE_LABELS.get(name, name), "state": _stage_state(per_stage.get(name, []))} for name in stages]
    if paused:
        segments = [{**seg, "state": "paused" if seg["state"] == "running" else seg["state"]} for seg in segments]
    finished = sum(seg["state"] in {"done", "skipped"} for seg in segments)
    current = next((seg for seg in segments if seg["state"] in {"running", "paused"}), None) or next((seg for seg in segments if seg["state"] == "pending"), None)
    where = current["stage"] if current else "Wrapping up"
    return {
        "kind": "paused" if paused else "running", "segments": segments, "finished": finished, "total": len(segments),
        "label": f"{'Paused at' if paused else 'Now:'} {where.lower() if paused else where}", "age": None,
    }


def _finished_scan(jobs: list, stages: tuple[str, ...], now: datetime) -> dict:
    last = max((_utc(j.finished_at) for j in jobs if j.finished_at), default=None)
    if last is None:
        return _no_scan(stages)
    batch = [j for j in jobs if j.finished_at and _utc(j.finished_at) >= last - timedelta(hours=6)]
    failed = sum(j.status == "failed" for j in batch)
    stopped = sum(j.status == "killed" for j in batch)
    kind = "failed" if failed and failed == len(batch) else "done"
    state = {"done": "done", "failed": "failed"}[kind]
    note = f" · {failed} of {len(batch)} runs failed" if failed and kind == "done" else ""
    note += f" · {stopped} stopped" if stopped else ""
    return {
        "kind": kind, "segments": [{"stage": STAGE_LABELS.get(name, name), "state": state} for name in stages],
        "finished": len(stages) if kind == "done" else 0, "total": len(stages),
        "label": ("Scan failed" if kind == "failed" else "Scan finished") + note, "age": (now - last).total_seconds(),
    }


def _no_scan(stages: tuple[str, ...]) -> dict:
    return {"kind": "none", "segments": [{"stage": STAGE_LABELS.get(name, name), "state": "pending"} for name in stages],
            "finished": 0, "total": len(stages), "label": "No scan yet", "age": None}


def _scans(slugs: dict[int, str], stages: tuple[str, ...]) -> dict[int, dict]:
    now = datetime.now(timezone.utc)
    by_program: dict[int, list] = defaultdict(list)
    for job in PipelineJob.query.filter(PipelineJob.resumable.is_(True)).with_entities(
        PipelineJob.id, PipelineJob.program_id, PipelineJob.run_id, PipelineJob.status, PipelineJob.started_at, PipelineJob.finished_at
    ).all():
        by_program[job.program_id].append(job)
    queued_ids = sorted(job.id for jobs in by_program.values() for job in jobs if job.status == "queued")
    scans = {}
    for pid, slug in slugs.items():
        jobs = by_program.get(pid, [])
        recent = [j for j in jobs if j.status in ACTIVE | {"paused"} and (_utc(j.started_at) or now) > now - STALE_AFTER]
        if recent:
            recent.sort(key=lambda j: _utc(j.started_at) or now, reverse=True)
            scan = _live_scan(slug, recent, paused=not any(j.status in ACTIVE for j in recent), stages=stages)
            if scan is None:
                scans[pid] = _finished_scan(jobs, stages, now)  # jobs = by_program.get(pid, [])
                continue
            if scan["kind"] == "running" and all(j.status == "queued" for j in recent if j.status in ACTIVE):
                first = min(j.id for j in recent if j.status == "queued")
                scan.update(kind="queued", label=f"Queued, {queued_ids.index(first) + 1} of {len(queued_ids)} in line")
            scans[pid] = scan
        else:
            scans[pid] = _finished_scan(jobs, stages, now) if jobs else _no_scan(stages)
    return scans


def overview(programs) -> dict[int, dict]:
    """{program_id: {surface, severity, scan}} for the programs list."""
    from ..pipelines.checkpoint import DEFAULT_STAGES

    surface, severity = _surface(), _severities()
    scans = _scans({p.id: p.workspace_slug for p in programs}, DEFAULT_STAGES)
    empty_surface = {"hosts": 0, "live": 0, "endpoints": 0}
    return {
        p.id: {"surface": surface.get(p.id, empty_surface), "severity": severity.get(p.id) or dict.fromkeys(SEVERITIES, 0), "scan": scans[p.id]}
        for p in programs
    }
