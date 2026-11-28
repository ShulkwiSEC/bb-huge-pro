"""Helpers shared by the 2026-11 recon stages (takeover, intel, cloud, fuzz, leaks, api, js endpoints, probes, monitor)."""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from ..checkpoint.state import OUTPUT_FILES, _chunk_units, _read_snapshot, _run_command, _utcnow, check_stop, http_log, interruptible_sleep, load_state


def rows_of(run_dir: Path, stage: str) -> list[dict]:
    """Committed rows of an upstream stage of THIS run. Empty when it has no output here.

    Never reads another run's or the workspace's data: the executor either seeds a required upstream output into this run
    (logged) or blocks the stage, so a stage can no longer act on stale hosts of an earlier or foreign run."""
    filename = OUTPUT_FILES.get(stage)
    path = run_dir / filename if filename else None
    return [row for row in _read_snapshot(run_dir, filename) if isinstance(row, dict)] if path and path.is_file() else []


def live_hosts(run_dir: Path, guard, *, cap: int | None = None) -> list[dict]:
    """One {identifier, url, ips} row per live, in-scope host, sorted for a stable input hash."""
    by_host: dict[str, dict] = {}
    for row in sorted(rows_of(run_dir, "liveness"), key=lambda r: r.get("identifier", "")):
        if row.get("live", True) and row.get("url") and guard.allows(row.get("identifier", "")):
            by_host.setdefault(row["identifier"], {"identifier": row["identifier"], "url": row["url"], "ips": row.get("ips") or []})
    return list(by_host.values())[:cap]


def source_units(rows: list, size: int, sources: list[str]) -> list[dict]:
    """One run of chunk units per source over the same input rows, with unique stage-wide sequence numbers."""
    units: list[dict] = []
    for source in sources:
        for unit in _chunk_units(rows, size, source=source):
            units.append({**unit, "seq": len(units) + 1, "id": f"{source}:{unit['seq']}"})
    return units


def rate_of(state_path: Path, stage: str, default: float) -> float:
    return float((load_state(state_path).get("policy", {}).get(stage) or {}).get("rate") or default)


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def jsonl(lines: list[str]):
    for line in lines:
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            yield data


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url: str, *, data: bytes | None = None, headers: dict | None = None, timeout: int = 10, limit: int = 200_000, follow: bool = True) -> tuple[int, dict, str] | None:
    """One GET (or POST with `data`): (status, lowercase headers, body[:limit]); None on a network failure. 4xx/5xx are answers, not errors."""
    check_stop()  # OperatorStop is a BaseException: the `except OSError` below can never swallow a kill/pause
    request = Request(url, data=data, headers={"User-Agent": "bb-huge-recon/1", **(headers or {})})
    method, started = "POST" if data is not None else "GET", time.monotonic()
    try:
        with (urlopen if follow else build_opener(_NoRedirect).open)(request, timeout=timeout) as response:
            body = response.read(limit).decode("utf-8", "replace")
            http_log(method, url, response.status, len(body), started)
            return response.status, {k.lower(): v for k, v in response.headers.items()}, body
    except HTTPError as exc:
        body = exc.read(limit).decode("utf-8", "replace")
        http_log(method, url, exc.code, len(body), started)
        return exc.code, {k.lower(): v for k, v in exc.headers.items()}, body
    except OSError as exc:
        http_log(method, url, f"error {exc}", 0, started)
        return None


def fetch_js(run_dir: Path, url: str, rate: float | None = None, limit: int = 3_000_000) -> Path | None:
    """Download a JS file once per run into run_dir/js_cache and return its path (None if it is not really JavaScript).

    Every JS-reading stage goes through here, so a bundle is requested one time no matter how many tools parse it."""
    cache = run_dir / "js_cache"
    path = cache / f"{hashlib.sha1(url.encode()).hexdigest()[:20]}.js"
    if path.is_file():
        return path
    if rate:
        interruptible_sleep(1 / rate)
    answer = fetch(url, limit=limit)
    if not answer or answer[0] != 200 or answer[2].lstrip()[:1] == "<":  # HTML on a .js URL is a soft 404
        return None
    cache.mkdir(parents=True, exist_ok=True)
    path.write_text(answer[2], encoding="utf-8")
    return path


def dedup_urls(urls, cap: int) -> list[str]:
    """Keep one URL per (host, path, parameter-name set): the cheap equivalent of `uro` without another dependency."""
    seen, kept = set(), []
    for url in sorted(set(urls)):
        parsed = urlparse(url)
        names = tuple(sorted(re.findall(r"(?:^|&)([^=&]+)", parsed.query)))
        key = (parsed.hostname, re.sub(r"/\d+(?=/|$)", "/{n}", parsed.path), names)
        if key not in seen:
            seen.add(key)
            kept.append(url)
        if len(kept) >= cap:
            break
    return kept


__all__ = ["rows_of", "live_hosts", "source_units", "rate_of", "host_of", "jsonl", "fetch", "fetch_js", "dedup_urls", "_run_command", "_utcnow"]
