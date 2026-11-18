"""Stage 8 - JavaScript discovery with subjs: which script files do the live pages load?

subjs does one GET per page and prints the script URLs. It is run one page at a time (so every JS file is
attributed to the page that loads it), single worker, paced by the program's explicit rate ceiling.
Only in-scope JS hosts are kept (the executor drops the rest); js_secret_mining reads this file next.
"""

from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import OUTPUT_FILES, UnitResult, _binary, _chunk_units, _read_snapshot, _run_command, _utcnow, load_state

TOOLS = ("subjs",)


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    path = run_dir / OUTPUT_FILES["liveness"]
    liveness = _read_snapshot(run_dir, OUTPUT_FILES["liveness"]) if path.exists() else []
    rows = [{"identifier": r["identifier"], "url": r["url"]} for r in sorted(
        (r for r in liveness if isinstance(r, dict) and r.get("live", True) and r.get("url") and snapshot_guard.allows(r.get("identifier", ""))),
        key=lambda r: r["identifier"])]
    return "inputs/js_discovery.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["js_discovery"], source="subjs")


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rate = (load_state(state_path).get("policy", {}).get("js_discovery") or {}).get("rate")
    rows, seen = [], set()
    for index, item in enumerate(items):
        if rate and index:
            time.sleep(1 / rate)
        # subjs reads page URLs from stdin and prints the script URLs they reference
        for line in _run_command(state_path, "js_discovery", unit, [_binary("subjs"), "-c", "1", "-t", "15"], input_text=item["url"] + "\n", timeout=120):
            parsed = urlparse(line)
            if parsed.scheme in {"http", "https"} and parsed.hostname and line not in seen:
                seen.add(line)
                # `identifier` is the JS host so scope filtering judges where the file lives, not the page that loads it
                rows.append({"identifier": parsed.hostname.lower(), "url": line, "found_on": item["url"], "path": parsed.path, "protocol": parsed.scheme, "found_at": _utcnow()})
    return UnitResult(rows)
