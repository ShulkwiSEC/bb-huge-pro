"""Stage 3 — URL discovery, zero AI tokens.

Crawlers (visit each live host and follow its links): katana, gospider, hakrawler.
Archives / OSINT (never touch the target): gau, waybackurls, CDX, theHarvester.
"""

from __future__ import annotations

import json
import os
import tempfile
import ipaddress
import math
from pathlib import Path
from urllib.parse import quote, urlparse

from app.pipelines.recon.automatic_scripts import _parse_url

from ...checkpoint.state import OUTPUT_FILES, UnitResult, _binary, _chunk_units, _http_text, _read_snapshot, _run_command, _utcnow, load_state
from .._common import source_units

CRAWLERS = ("katana", "gospider", "hakrawler")
TOOLS = ("katana", "gau", "waybackurls", "gospider", "hakrawler")


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    target = state["target"]
    live_path = run_dir / OUTPUT_FILES["liveness"]
    live = _read_snapshot(run_dir, OUTPUT_FILES["liveness"]) if live_path.exists() else []
    rows = [row for row in live if isinstance(row, dict) and row.get("live", True) and snapshot_guard.allows(row.get("identifier", ""))]
    if state.get("selected_tool") == "katana" and not rows:
        rows = [{"identifier": target}]
    relative = "inputs/historical_urls.jsonl"
    units = source_units(rows, state["chunk_sizes"]["historical_urls"], list(CRAWLERS))
    next_seq = len(units) + 1
    for source in ("gau", "waybackurls", "cdx", "theHarvester"):
        unit = _chunk_units([target], 1, source=source)[0]
        unit.update(seq=next_seq, id=f"{source}:{target}", literal_items=[target])
        if source == "cdx":
            unit["cursor"] = None
        units.append(unit)
        next_seq += 1
    return relative, rows, units


HARVESTER_SOURCES = os.environ.get("BB_HARVESTER_SOURCES", "crtsh,rapiddns,hackertarget,otx,urlscan,duckduckgo")


def _theharvester_urls(state_path: Path, unit: dict, target: str) -> list[str]:
    """theHarvester (OSINT sources only) -> https://<host>/ for every host it names under the target."""
    with tempfile.TemporaryDirectory(prefix="bbh-") as temp:  # outside .parts: theHarvester writes nothing inside dot-directories
        base = Path(temp) / "harvest"
        _run_command(state_path, "historical_urls", unit,
                     [_binary("theHarvester"), "-d", target, "-b", HARVESTER_SOURCES, "-l", "300", "-f", str(base)], timeout=900, cwd=Path(temp))
        try:
            data = json.loads(Path(f"{base}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
    hosts = {str(entry).split(":")[0].strip().lower() for entry in data.get("hosts", [])}
    return [f"https://{host}/" for host in sorted(hosts) if host and not host.startswith("*") and host.endswith(target)]


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def parse_gospider(lines: list[str]) -> list[str]:
    urls = []
    for line in lines:
        try:
            url = json.loads(line).get("output")
        except (json.JSONDecodeError, AttributeError):
            continue
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            urls.append(url)
    return urls


def _crawl(state_path: Path, unit: dict, source: str, items: list, rate) -> tuple[list[str], list[str]]:
    """gospider / hakrawler, one live host at a time. Returns (urls, warnings)."""
    lines, warnings = [], []
    if source == "hakrawler" and rate:
        return [], ["hakrawler has no rate limit; skipped because the program states a request ceiling"]
    for item in items:
        url = item.get("url") or f"https://{item['identifier']}"
        if source == "gospider":
            if _is_ip(urlparse(url).hostname or ""):
                warnings.append(f"gospider cannot crawl a bare IP address: {url}")
                continue
            command = [_binary("gospider"), "-s", url, "-d", "3", "-c", "1", "-t", "1", "-m", "10", "--sitemap", "-q", "--json"]
            if rate:
                command += ["-k", str(max(math.ceil(1 / rate), 1))]
            lines.extend(parse_gospider(_run_command(state_path, "historical_urls", unit, command, timeout=300)))
        else:
            lines.extend(_run_command(state_path, "historical_urls", unit, [_binary("hakrawler"), "-d", "3", "-t", "1", "-timeout", "180", "-u"],
                                      input_text=url + "\n", timeout=300))
    return lines, warnings


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    source = unit["source"]
    warnings: list[str] = []
    if source in {"gospider", "hakrawler"}:
        rate = (load_state(state_path).get("policy", {}).get("historical_urls") or {}).get("rate")
        lines, warnings = _crawl(state_path, unit, source, items, rate)
        cursor = None
    elif source == "katana":
        lines = []
        rate = (load_state(state_path).get("policy", {}).get("historical_urls") or {}).get("rate")
        for item in items:
            command = [_binary("katana"), "-u", item.get("url") or f"https://{item['identifier']}", "-d", "3", "-jc", "-kf", "all", "-silent", "-ct", "180s" if rate else "240s"]  # crawl time is always bounded
            if rate:  # explicit program ceiling: single worker, rate-limited
                command += ["-rl", str(max(int(rate), 1)), "-c", "1", "-p", "1"]
            lines.extend(_run_command(state_path, "historical_urls", unit, command))
        cursor = None
    elif source in {"gau", "waybackurls"}:
        target = str(items[0])
        command = [_binary("gau"), "--subs", target] if source == "gau" else [_binary("waybackurls")]
        lines = _run_command(
            state_path, "historical_urls", unit, command,
            input_text=f"{target}\n" if source == "waybackurls" else None,
        )
        cursor = None
    elif source == "theHarvester":
        lines = _theharvester_urls(state_path, unit, str(items[0]))
        cursor = None
    else:
        target = str(items[0])
        params = f"url=*.{quote(target)}/*&output=json&fl=original&filter=statuscode:200&collapse=urlkey&showResumeKey=true&limit=1000"
        if unit.get("cursor"):
            params += f"&resumeKey={quote(unit['cursor'])}"
        payload = _http_text(f"https://web.archive.org/cdx/search/cdx?{params}")
        data = json.loads(payload)
        lines = [row[0] for row in data[1:] if isinstance(row, list) and row]
        cursor = data[-1] if data and isinstance(data[-1], str) else None
    rows = []
    for url in lines:
        parsed = _parse_url(url)
        if parsed:
            parsed.update(discovered_by=source, found_at=_utcnow())
            rows.append(parsed)
    return UnitResult(rows, cursor, warnings)
