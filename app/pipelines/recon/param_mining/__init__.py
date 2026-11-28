"""Stage 10 - parameter mining: ParamSpider (web archive, passive) and Arjun (active, policy-gated).

ParamSpider never contacts the target; the same goes for the `archive` units, which read the parameter names straight out of the
query strings the historical_urls stage already collected. Arjun sends wordlist requests to it, so its units exist only when the
program rules explicitly allow scanning (the executor records that as state["policy"]["param_mining"]["active"]).
Arjun is then slow on purpose: its 835-word `small.txt`, one thread, 1 s between requests, a few URLs per run
(`BB_ARJUN_MAX_URLS`, default 15).
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _chunk_units, _run_command, _utcnow
from .._common import dedup_urls
from .handoff import archive_url, balanced, keep_live, live_bases, own_rows, status_of, stop

TOOLS = ("paramspider", "arjun")


def _arjun_wordlist() -> str | None:
    if os.environ.get("BB_ARJUN_WORDLIST"):
        return os.environ["BB_ARJUN_WORDLIST"]
    found = sorted(Path.home().glob(".local/share/pipx/venvs/arjun/lib/python*/site-packages/arjun/db/small.txt"))
    return str(found[0]) if found else None


ARCHIVE_CHUNK = 200


def _arjun_targets(run_dir: Path, live: dict[str, str] | None, snapshot_guard) -> list[dict]:
    """Real pages first (brute-forced hits that answered, API endpoints), live host roots last: roots are the least likely to hide parameters."""
    pages = [r["url"] for stage in ("dir_bruteforce", "content_fuzz") for r in own_rows(run_dir, stage)
             if r.get("url") and not r.get("directory") and r.get("kind") != "vhost" and (status_of(r) or 0) in range(200, 300)]
    pages += [r["url"] for r in own_rows(run_dir, "api_discovery") if r.get("url") and r.get("kind") in {"openapi", "graphql", "actuator"}]
    roots = [r["url"] for r in sorted(own_rows(run_dir, "liveness"), key=lambda r: r.get("identifier", "")) if r.get("live", True) and r.get("url")]
    seen: set[str] = set()
    out = []
    for url in [*sorted(set(pages)), *roots]:
        host = (urlparse(url).hostname or "").lower()
        if url not in seen and host and keep_live(url, live) and snapshot_guard.allows(host):
            seen.add(url)
            out.append({"kind": "arjun", "identifier": host, "url": url})
    return balanced(out, lambda r: r["identifier"], int(os.environ.get("BB_ARJUN_MAX_URLS", "15")))


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    target = state["target"]
    live = live_bases(run_dir)
    units = [{**_chunk_units([target], 1, source="paramspider")[0], "seq": 1, "id": f"paramspider:{target}", "literal_items": [target]}]
    # offline: parameter names already present in archived/crawled URLs (zero requests, no tool)
    urls = [u for r in own_rows(run_dir, "historical_urls") if "?" in (r.get("path") or "") and (u := archive_url(r, live))]
    archive = [{"kind": "archive", "identifier": urlparse(u).hostname.lower(), "url": u} for u in dedup_urls(urls, 2000)
               if keep_live(u, live) and snapshot_guard.allows(urlparse(u).hostname or "")]
    rows: list[dict] = list(archive)
    for unit in _chunk_units(archive, ARCHIVE_CHUNK, source="archive"):
        units.append({**unit, "seq": len(units) + 1, "id": f"archive:{unit['seq']}"})
    if (state.get("policy", {}).get("param_mining") or {}).get("active"):
        targets = _arjun_targets(run_dir, live, snapshot_guard)
        for unit in _chunk_units(targets, 1, source="arjun"):
            units.append({**unit, "seq": len(units) + 1, "id": f"arjun:{unit['seq']}", "input_start": unit["input_start"] + len(rows), "input_end": unit["input_end"] + len(rows)})
        rows += targets
    return "inputs/param_mining.jsonl", rows, units


def parse_paramspider(lines: list[str], source: str = "paramspider") -> list[dict]:
    rows, seen = [], set()
    for line in lines:
        parsed = urlparse(line)
        names = sorted(name for name in parse_qs(parsed.query, keep_blank_values=True) if name)  # `?=FUZZ` has no name
        if parsed.scheme in {"http", "https"} and parsed.hostname and names and line not in seen:
            seen.add(line)
            rows.append({"identifier": parsed.hostname.lower(), "url": line, "params": names, "source": source, "found_at": _utcnow()})
    return rows


def parse_arjun(text: str, identifier: str) -> list[dict]:
    try:
        data = json.loads(text) if text.strip() else {}
    except json.JSONDecodeError:
        return []
    rows = []
    for url, detail in (data.items() if isinstance(data, dict) else []):
        names = sorted((detail or {}).get("params") or [])
        if names:
            rows.append({"identifier": identifier, "url": url, "params": names, "method": (detail or {}).get("method", "GET"), "source": "arjun", "found_at": _utcnow()})
    return rows


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    if unit["source"] == "paramspider":
        with tempfile.TemporaryDirectory(prefix="bbh-") as temp:  # outside .parts: theHarvester writes nothing inside dot-directories  # ParamSpider writes ./results/ next to where it runs
            lines = _run_command(state_path, "param_mining", unit, [_binary("paramspider"), "-d", str(items[0]), "-s"], timeout=600, cwd=Path(temp))
        return UnitResult(parse_paramspider(lines))
    if unit["source"] == "archive":
        return UnitResult(parse_paramspider([item["url"] for item in items], "historical"))
    wordlist = _arjun_wordlist()
    if not wordlist or not Path(wordlist).is_file():
        return UnitResult([], warnings=["arjun skipped: no small wordlist found (set BB_ARJUN_WORDLIST)"])
    rows = []
    for item in items:
        stop(state_path)
        with tempfile.TemporaryDirectory(prefix="bbh-") as temp:  # outside .parts: theHarvester writes nothing inside dot-directories
            out = Path(temp) / "arjun.json"
            command = [_binary("arjun"), "-u", item["url"], "-w", wordlist, "-t", "1", "-d", "1", "-T", "15", "--stable", "-q", "-oJ", str(out)]
            try:
                _run_command(state_path, "param_mining", unit, command, timeout=900)
            except UnitFailure as failure:
                stop(state_path)  # a kill is not "no parameters found": never fall through to the next URL
                if failure.retryable or not out.exists():
                    raise
            rows += parse_arjun(out.read_text(encoding="utf-8") if out.exists() else "", item["identifier"])
    return UnitResult(rows)
