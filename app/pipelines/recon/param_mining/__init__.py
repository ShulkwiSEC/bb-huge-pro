"""Stage 10 - parameter mining: ParamSpider (web archive, passive) and Arjun (active, policy-gated).

ParamSpider never contacts the target. Arjun sends wordlist requests to it, so its units exist only when the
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

from ...checkpoint.state import OUTPUT_FILES, UnitFailure, UnitResult, _binary, _chunk_units, _read_snapshot, _run_command, _utcnow, load_state

TOOLS = ("paramspider", "arjun")


def _arjun_wordlist() -> str | None:
    if os.environ.get("BB_ARJUN_WORDLIST"):
        return os.environ["BB_ARJUN_WORDLIST"]
    found = sorted(Path.home().glob(".local/share/pipx/venvs/arjun/lib/python*/site-packages/arjun/db/small.txt"))
    return str(found[0]) if found else None


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    target = state["target"]
    units = [{**_chunk_units([target], 1, source="paramspider")[0], "seq": 1, "id": f"paramspider:{target}", "literal_items": [target]}]
    rows: list[dict] = []
    if (state.get("policy", {}).get("param_mining") or {}).get("active"):
        path = run_dir / OUTPUT_FILES["liveness"]
        liveness = _read_snapshot(run_dir, OUTPUT_FILES["liveness"]) if path.exists() else []
        by_host = {}
        for row in sorted((r for r in liveness if isinstance(r, dict) and r.get("live", True) and r.get("url")), key=lambda r: r["identifier"]):
            if snapshot_guard.allows(row["identifier"]):
                by_host.setdefault(row["identifier"], {"identifier": row["identifier"], "url": row["url"]})
        rows = list(by_host.values())[: int(os.environ.get("BB_ARJUN_MAX_URLS", "15"))]
        for unit in _chunk_units(rows, 1, source="arjun"):
            units.append({**unit, "seq": unit["seq"] + 1, "id": f"arjun:{unit['seq'] + 1}"})
    return "inputs/param_mining.jsonl", rows, units


def parse_paramspider(lines: list[str]) -> list[dict]:
    rows, seen = [], set()
    for line in lines:
        parsed = urlparse(line)
        names = sorted(name for name in parse_qs(parsed.query, keep_blank_values=True) if name)  # `?=FUZZ` has no name
        if parsed.scheme in {"http", "https"} and parsed.hostname and names and line not in seen:
            seen.add(line)
            rows.append({"identifier": parsed.hostname.lower(), "url": line, "params": names, "source": "paramspider", "found_at": _utcnow()})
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
    wordlist = _arjun_wordlist()
    if not wordlist or not Path(wordlist).is_file():
        return UnitResult([], warnings=["arjun skipped: no small wordlist found (set BB_ARJUN_WORDLIST)"])
    rows = []
    for item in items:
        with tempfile.TemporaryDirectory(prefix="bbh-") as temp:  # outside .parts: theHarvester writes nothing inside dot-directories
            out = Path(temp) / "arjun.json"
            command = [_binary("arjun"), "-u", item["url"], "-w", wordlist, "-t", "1", "-d", "1", "-T", "15", "--stable", "-q", "-oJ", str(out)]
            try:
                _run_command(state_path, "param_mining", unit, command, timeout=900)
            except UnitFailure as failure:
                if failure.retryable or not out.exists():
                    raise
            rows += parse_arjun(out.read_text(encoding="utf-8") if out.exists() else "", item["identifier"])
    return UnitResult(rows)
