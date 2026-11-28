"""Upstream handoff shared by the crawl / probe / JS stages (historical_urls .. js_endpoints).

Strictly downstream and strictly this run: every reader below opens files of `run_dir` only (never another run, never the workspace),
so a missing upstream means "no input" and the engine decides whether to block or seed the stage.
"""

from __future__ import annotations

import itertools
import re
import time
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint import state as _state
from ...checkpoint.state import OUTPUT_FILES, _read_snapshot

check_stop = getattr(_state, "check_stop", lambda state_path: None)  # engine contract; no-op until the engine helper is merged
_DEFAULT_PORT = {"http": 80, "https": 443}


def pause(state_path: Path, seconds: float) -> None:
    """Sleep in 1 s slices so a kill/pause lands within a second."""
    end = time.monotonic() + seconds
    while True:
        check_stop(state_path)
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(1.0, left))


def rows(run_dir: Path, stage: str) -> list[dict]:
    """Committed dict rows of an upstream stage in THIS run (empty when it has not produced a file)."""
    name = OUTPUT_FILES[stage]
    return [r for r in _read_snapshot(run_dir, name) if isinstance(r, dict)] if (run_dir / name).is_file() else []


def _origin(url: str, host: str) -> tuple[str, str] | None:
    """(origin, url) pinned to `host`: a redirect to another host must never move a probe off the in-scope identifier."""
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme not in _DEFAULT_PORT or not parsed.hostname:
        return None
    netloc = f"[{host}]" if ":" in host else host
    if port and port != _DEFAULT_PORT[parsed.scheme]:
        netloc += f":{port}"
    origin = f"{parsed.scheme}://{netloc}"
    return origin, (url if parsed.hostname == host else origin + "/")


def origin_of(url: str) -> str | None:
    """scheme://host[:port] with default ports dropped (the key web_targets uses), or None for a non-web URL."""
    host = (urlparse(url).hostname or "").lower()
    pinned = _origin(url, host) if host else None
    return pinned[0] if pinned else None


def _rank(status) -> int:
    code = status if isinstance(status, int) else 0
    return 0 if 200 <= code < 300 else 1 if code in (401, 403) else 2 if 300 <= code < 400 else 3


def web_targets(run_dir: Path, guard, *, cap: int | None = None) -> list[dict]:
    """One row per live in-scope web origin: liveness hosts + port_scan alt-port web services, with tech hints merged in.

    Row: {identifier, url, origin, ips, tech, status, cdn}. Ordered by usefulness (2xx, auth walls, redirects, errors; main port first),
    not alphabetically, so a cap keeps the best hosts."""
    tech: dict[str, set] = {}
    for r in rows(run_dir, "tech_fingerprint"):
        tech.setdefault(str(r.get("identifier", "")).lower(), set()).update(r.get("tech") or [])
    found: dict[str, dict] = {}

    def add(host, url, ips, tech_list, status, cdn, alt):
        host = str(host or "").lower()
        pinned = _origin(url or "", host) if host and guard.allows(host) else None
        if not pinned:
            return
        origin, final = pinned
        row = found.setdefault(origin, {"identifier": host, "url": final, "origin": origin, "ips": [], "tech": set(), "status": status, "cdn": cdn, "_alt": alt})
        row["ips"] = sorted({*row["ips"], *[i for i in ips if i]})
        row["tech"] |= set(tech_list or [])
        row["status"] = row["status"] if row["status"] is not None else status
        row["_alt"] = row["_alt"] and alt

    for r in rows(run_dir, "liveness"):
        if r.get("live", True) and r.get("url"):
            add(r.get("identifier"), r["url"], r.get("ips") or [], r.get("tech"), r.get("status_code"), r.get("cdn"), False)
    for r in rows(run_dir, "port_scan"):
        web = r.get("web")
        if isinstance(web, dict) and web.get("url"):
            add(r.get("identifier"), web["url"], [r.get("ip")], web.get("tech"), web.get("status_code"), None, True)
    out = []
    for row in sorted(found.values(), key=lambda r: (_rank(r["status"]), r["_alt"], r["identifier"], r["origin"])):
        row.pop("_alt")
        out.append({**row, "tech": sorted({*row["tech"], *tech.get(row["identifier"], ())})})
    return out[:cap]


def url_of(row: dict) -> str:
    return row.get("url") or f"{row.get('protocol', 'https')}://{row.get('identifier', '')}{row.get('path', '/') or '/'}"


def path_hints(run_dir: Path, guard) -> dict[str, list[str]]:
    """host -> distinct paths (no query) already seen by historical_urls / dir_bruteforce / content_fuzz hits, for in-scope hosts."""
    seen: dict[str, dict[str, None]] = {}
    for stage in ("historical_urls", "dir_bruteforce", "content_fuzz"):
        for r in rows(run_dir, stage):
            if stage != "historical_urls" and r.get("status") in (404, 400, 500, 502, 503):
                continue
            parsed = urlparse(url_of(r))
            host = (parsed.hostname or "").lower()
            if host and parsed.path and guard.allows(host):
                seen.setdefault(host, {})[parsed.path] = None
    return {host: list(paths) for host, paths in seen.items()}


def dir_prefixes(paths: list[str], limit: int = 3) -> list[str]:
    """Most frequent first path segments that look like application directories (/app, /portal): where a stray .env or .git may live."""
    count: dict[str, int] = {}
    for path in paths:
        parts = [p for p in path.split("/") if p]
        if len(parts) > 1 or (parts and path.endswith("/")):
            if "." not in parts[0] and re.fullmatch(r"[\w-]{1,40}", parts[0]):
                count[parts[0]] = count.get(parts[0], 0) + 1
    return ["/" + name for name, _ in sorted(count.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]]


def js_candidates(run_dir: Path, guard, cap: int) -> list[dict]:
    """The ONE list of script URLs js_secret_mining and js_endpoints both read: {identifier, url, path, protocol}.

    Scripts loaded by live pages (js_discovery) first, then .js URLs from historical_urls on hosts that are live in this run, de-duplicated and
    interleaved host by host so a cap never drops whole hosts."""
    live = {t["identifier"] for t in web_targets(run_dir, guard)}
    ranked: list[tuple[int, str]] = []
    for r in rows(run_dir, "js_discovery"):
        if r.get("url"):
            ranked.append((1 if r.get("found_on") == "historical_urls" else 0, r["url"]))
    for r in rows(run_dir, "historical_urls"):
        url = url_of(r)
        if urlparse(url).path.lower().endswith(".js") and (not live or (urlparse(url).hostname or "").lower() in live):
            ranked.append((1, url))
    by_host: dict[str, dict[str, None]] = {}
    seen: set[str] = set()
    for _, url in sorted(ranked):  # live-page scripts (0) sort ahead of archive ones (1)
        host = (urlparse(url).hostname or "").lower()
        if host and url not in seen and guard.allows(host):
            seen.add(url)
            by_host.setdefault(host, {})[url] = None
    flat = (url for batch in itertools.zip_longest(*[iter(urls) for _, urls in sorted(by_host.items())]) for url in batch if url)
    return [{"identifier": (urlparse(u).hostname or "").lower(), "url": u, "path": urlparse(u).path, "protocol": urlparse(u).scheme} for u in itertools.islice(flat, cap)]
