"""Handoff helpers shared by the late recon stages (js_deep ... change_monitor): liveness-aware URL rebasing, fair per-host caps,
one status key, and a stop check that is safe to call from unit tests. Reads only the run's own directory."""

from __future__ import annotations

from itertools import zip_longest
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint import state as engine
from ...checkpoint.state import OUTPUT_FILES, PipelineError, _read_snapshot


def stop(state_path: Path) -> None:
    """Raise OperatorStop when kill/pause was requested; a missing/unreadable state file (unit tests) is not a stop."""
    try:
        engine.check_stop(state_path)
    except (PipelineError, OSError):
        pass


def own_rows(run_dir: Path, stage: str) -> list[dict]:
    """Committed rows of an upstream stage from THIS run's directory only: no fallback to another run, target or workspace file."""
    path = run_dir / OUTPUT_FILES[stage]
    return [row for row in _read_snapshot(run_dir, OUTPUT_FILES[stage]) if isinstance(row, dict)] if path.is_file() else []


def live_bases(run_dir: Path) -> dict[str, str] | None:
    """{host: 'scheme://netloc'} of live hosts from this run's liveness, or None when liveness produced nothing (unknown, do not filter)."""
    rows = own_rows(run_dir, "liveness")
    if not rows:
        return None
    return {r["identifier"].lower(): f"{urlparse(r['url']).scheme}://{urlparse(r['url']).netloc}" for r in rows if r.get("live", True) and r.get("url") and r.get("identifier")}


def keep_live(url: str, live: dict[str, str] | None) -> bool:
    return live is None or (urlparse(url).hostname or "").lower() in live


def archive_url(row: dict, live: dict[str, str] | None) -> str | None:
    """URL of a historical_urls row on the scheme/port liveness actually found (archives record stale http/https), None when the host is dead."""
    host = (row.get("identifier") or "").lower()
    if not host or (live is not None and host not in live):
        return None
    return f"{(live or {}).get(host) or (row.get('protocol') or 'https') + '://' + host}{row.get('path') or '/'}"


def status_of(row: dict) -> int | None:
    """dir_bruteforce/content_fuzz write `status`, liveness/bypass write `status_code`."""
    value = row.get("status") if row.get("status") is not None else row.get("status_code")
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def balanced(items: list, host_of, cap: int) -> list:
    """First `cap` items taking one per host in turn, each host keeping its own order, so no host starves the rest."""
    groups: dict[str, list] = {}
    for item in items:
        groups.setdefault(host_of(item), []).append(item)
    return [item for batch in zip_longest(*groups.values()) for item in batch if item is not None][:cap]
