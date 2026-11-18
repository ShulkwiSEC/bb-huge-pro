"""Stage 3 — historical URL mining (katana/gau/waybackurls/CDX), zero AI tokens."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from urllib.parse import quote

from app.pipelines.recon.automatic_scripts import _parse_url

from ...checkpoint.state import OUTPUT_FILES, UnitResult, _binary, _chunk_units, _http_text, _read_snapshot, _run_command, _utcnow, load_state

TOOLS = ("katana", "gau", "waybackurls")


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    target = state["target"]
    live_path = run_dir / OUTPUT_FILES["liveness"]
    live = _read_snapshot(run_dir, OUTPUT_FILES["liveness"]) if live_path.exists() else []
    rows = [row for row in live if isinstance(row, dict) and row.get("live", True) and snapshot_guard.allows(row.get("identifier", ""))]
    if state.get("selected_tool") == "katana" and not rows:
        rows = [{"identifier": target}]
    relative = "inputs/historical_urls.jsonl"
    units = _chunk_units(rows, state["chunk_sizes"]["historical_urls"], source="katana")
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


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    source = unit["source"]
    if source == "katana":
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
    return UnitResult(rows, cursor)
