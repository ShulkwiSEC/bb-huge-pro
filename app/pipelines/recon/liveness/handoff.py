"""Handoff helpers for the early recon stages: read upstream only from this run, and one consolidated view of live web targets.

`web_targets` merges the httpx view (liveness, final same-host URL after redirects) with port_scan's alt-port web
services, so tech_fingerprint, cve_match and later stages read ONE list instead of two inconsistent httpx views.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import OUTPUT_FILES, _read_snapshot, check_stop as stop_check  # noqa: F401  (re-exported: the one kill/pause poll)


def own_rows(run_dir: Path, stage: str) -> list[dict]:
    """Committed rows of an upstream stage from THIS run only (empty when it did not run): never another run's or target's data."""
    name = OUTPUT_FILES.get(stage)
    return [r for r in _read_snapshot(run_dir, name) if isinstance(r, dict)] if name and (run_dir / name).is_file() else []


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def web_targets(run_dir: Path, guard) -> list[dict]:
    """One row per live in-scope web URL: {identifier, url, probe_url, source, status_code, tech, server, ips, favicon, port}, sorted."""
    found: dict[str, dict] = {}
    for row in sorted(own_rows(run_dir, "liveness"), key=lambda r: r.get("identifier", "")):
        ident = row.get("identifier", "")
        if not (row.get("live", True) and row.get("url") and guard.allows(ident)):
            continue
        final = row.get("final_url")
        url = final if final and host_of(final) == ident and guard.allows(final) else row["url"]  # same-host redirect target = the real app page
        found.setdefault(url, {"identifier": ident, "url": url, "probe_url": row["url"], "source": "liveness", "status_code": row.get("status_code"),
                               "tech": list(row.get("tech") or []), "server": row.get("server"), "ips": list(row.get("ips") or []),
                               "favicon": row.get("favicon"), "port": urlparse(url).port})
    for row in own_rows(run_dir, "port_scan"):
        web, ident = row.get("web") or {}, row.get("identifier", "")
        url = web.get("url")
        if url and guard.allows(ident) and guard.allows(url):
            found.setdefault(url, {"identifier": ident, "url": url, "probe_url": url, "source": "port_scan", "status_code": web.get("status_code"),
                                   "tech": list(web.get("tech") or []), "server": web.get("server"), "ips": [row["ip"]] if row.get("ip") else [],
                                   "favicon": None, "port": row.get("port")})
    return sorted(found.values(), key=lambda t: (t["identifier"], t["url"]))
