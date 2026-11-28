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

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _chunk_units, _http_text, _run_command, _utcnow, load_state
from .._common import source_units
from .handoff import check_stop, rows as upstream_rows, web_targets

CRAWLERS = ("katana", "gospider", "hakrawler")
TOOLS = ("katana", "gau", "waybackurls", "gospider", "hakrawler")


def archive_roots(state: dict, run_dir: Path, snapshot_guard) -> list[str]:
    """The program target plus every other in-scope apex discovery found (archive tools only know domains, not hosts)."""
    target = state["target"]
    roots = [target]
    for row in upstream_rows(run_dir, "discovery"):
        host = str(row.get("identifier") or "").lower()
        labels = host.split(".")
        # ponytail: last two labels, no public-suffix list; add one if a program lives under a co.uk-style suffix
        apex = ".".join(labels[-2:])
        if len(labels) >= 2 and not _is_ip(host) and apex not in roots and not host.endswith("." + target) and snapshot_guard.allows(apex):
            roots.append(apex)
    return roots[: int(os.environ.get("BB_ARCHIVE_ROOTS", "5"))]


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    target = state["target"]
    # crawlers visit the consolidated live web origins (liveness + port_scan alt ports), best hosts first
    rows = [{"identifier": t["identifier"], "url": t["url"]} for t in web_targets(run_dir, snapshot_guard)]
    if state.get("selected_tool") == "katana" and not rows:
        rows = [{"identifier": target}]
    relative = "inputs/historical_urls.jsonl"
    rate = (state.get("policy", {}).get("historical_urls") or {}).get("rate")
    crawlers = [c for c in CRAWLERS if not (c == "hakrawler" and rate)]  # hakrawler cannot be rate limited: no unit instead of a skipped "completed" one
    units = source_units(rows, state["chunk_sizes"]["historical_urls"], crawlers)
    next_seq = len(units) + 1
    for root in archive_roots(state, run_dir, snapshot_guard):
        for source in ("gau", "waybackurls", "cdx", "theHarvester"):
            unit = _chunk_units([root], 1, source=source)[0]
            unit.update(seq=next_seq, id=f"{source}:{root}", literal_items=[root])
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
    return [f"https://{host}/" for host in sorted(hosts) if host and not host.startswith("*") and (host == target or host.endswith("." + target))]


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


def _per_host(state_path: Path, unit: dict, items: list, run_one) -> tuple[list[str], list[str]]:
    """Run `run_one(item)` per host with a stop check before each; one bad host is a warning, not the loss of the whole chunk."""
    lines, warnings, last = [], [], None
    for item in items:
        check_stop(state_path)
        try:
            lines.extend(run_one(item) or [])
        except UnitFailure as failure:
            last = failure
            warnings.append(f"{item.get('url') or item.get('identifier')}: {str(failure)[:160]}")
    if last and not lines and len(warnings) == len(items):
        raise last  # every host failed: let the executor retry / fail the unit
    return lines, warnings


def _crawl(state_path: Path, unit: dict, source: str, items: list, rate) -> tuple[list[str], list[str]]:
    """gospider / hakrawler, one live host at a time. Returns (urls, warnings)."""
    if source == "hakrawler" and rate:
        return [], ["hakrawler has no rate limit; skipped because the program states a request ceiling"]
    notes: list[str] = []

    def one(item):
        url = item.get("url") or f"https://{item['identifier']}"
        if source == "gospider":
            if _is_ip(urlparse(url).hostname or ""):
                notes.append(f"gospider cannot crawl a bare IP address: {url}")
                return []
            command = [_binary("gospider"), "-s", url, "-d", "3", "-c", "1", "-t", "1", "-m", "10", "--sitemap", "-q", "--json"]
            if rate:
                command += ["-k", str(max(math.ceil(1 / rate), 1))]
            return parse_gospider(_run_command(state_path, "historical_urls", unit, command, timeout=300))
        return _run_command(state_path, "historical_urls", unit, [_binary("hakrawler"), "-d", "3", "-t", "1", "-timeout", "180", "-u"], input_text=url + "\n", timeout=300)

    lines, warnings = _per_host(state_path, unit, items, one)
    return lines, notes + warnings


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    source = unit["source"]
    warnings: list[str] = []
    check_stop(state_path)
    if source in {"gospider", "hakrawler"}:
        rate = (load_state(state_path).get("policy", {}).get("historical_urls") or {}).get("rate")
        lines, warnings = _crawl(state_path, unit, source, items, rate)
        cursor = None
    elif source == "katana":
        rate = (load_state(state_path).get("policy", {}).get("historical_urls") or {}).get("rate")

        def katana(item):
            command = [_binary("katana"), "-u", item.get("url") or f"https://{item['identifier']}", "-d", "3", "-jc", "-kf", "all", "-silent", "-ct", "180s" if rate else "240s"]  # crawl time is always bounded
            if rate:  # explicit program ceiling: single worker, rate-limited
                command += ["-rl", str(max(int(rate), 1)), "-c", "1", "-p", "1"]
            return _run_command(state_path, "historical_urls", unit, command)

        lines, warnings = _per_host(state_path, unit, items, katana)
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
            # `path` keeps its legacy "?query" form for readers/natural key; `url` is the exact URL (scheme, port, query) for downstream stages
            parsed.update(url=url, discovered_by=source, found_at=_utcnow())
            rows.append(parsed)
    return UnitResult(rows, cursor, warnings)
