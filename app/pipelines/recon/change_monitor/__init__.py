"""Stage — what changed since the last finished run of the same target (zero network).

New assets are where untested bugs and first-report advantage live, so the last stage diffs this run's committed outputs
against the newest earlier completed run: new subdomains, newly live hosts, new URLs / JS bundles, new open ports, new
findings. The first run only records a `baseline` row. Rows are the alert feed; nothing is pushed anywhere from here.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import OUTPUT_FILES, UnitResult, _chunk_units, _run_dir, _utcnow, load_state

TOOLS = ("diff",)
# (kind, stage, key function over a row, flag) — only what is worth an alert
WATCHED = (
    ("new_subdomain", "discovery", lambda r: r.get("value") if r.get("category") == "subdomain" else None, "new-asset"),
    ("newly_live", "liveness", lambda r: r.get("identifier") if r.get("live") else None, "new-asset"),
    ("new_port", "port_scan", lambda r: f"{r.get('identifier')}:{r.get('port')}", "new-port"),
    ("new_url", "historical_urls", lambda r: f"{r.get('identifier')}{r.get('path')}", "new-url"),
    ("new_js", "js_discovery", lambda r: r.get("url"), "new-js"),
    ("new_cve", "cve_match", lambda r: f"{r.get('identifier')}:{r.get('cve')}", "new-finding"),
    ("new_takeover", "takeover_scan", lambda r: r.get("identifier"), "new-finding"),
    ("new_leak", "source_leaks", lambda r: f"{r.get('identifier')}:{r.get('kind')}:{r.get('url')}", "new-finding"),
    ("new_api", "api_discovery", lambda r: r.get("url"), "new-api"),
    ("new_bypass", "fuzz_bypass", lambda r: r.get("url"), "new-finding"),
    ("new_probe", "vuln_probes", lambda r: f"{r.get('kind')}:{r.get('url')}:{r.get('param')}", "new-finding"),
)


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    rows = [{"identifier": state["target"]}]
    return "inputs/change_monitor.jsonl", rows, _chunk_units(rows, 1, source="diff")


def previous_run(state_path: Path, state: dict) -> Path | None:
    """Newest earlier completed run directory for the same program+target, else None."""
    best = None
    for candidate in state_path.parent.glob("*.json"):
        try:
            other = load_state(candidate)
        except Exception:
            continue
        if (other["run_id"] != state["run_id"] and other["program_id"] == state["program_id"] and other["target"] == state["target"]
                and other["status"] in {"completed", "completed_with_errors"} and other["started_at"] < state["started_at"]
                and (best is None or other["started_at"] > best[0])):
            best = (other["started_at"], _run_dir(candidate, other))
    return best[1] if best else None


def keys(run_dir: Path, stage: str, key) -> dict[str, str]:
    """{watched key: host the row is about}; the host is what the executor's scope filter judges."""
    path = run_dir / OUTPUT_FILES[stage]
    found: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and (value := key(row)):
            found[str(value)] = (row.get("identifier") or urlparse(row.get("url") or "").hostname or str(row.get("value") or "")).lower()
    return found


def diff_runs(old: Path, new: Path) -> list[dict]:
    now, rows = _utcnow(), []
    for kind, stage, key, flag in WATCHED:
        before, after = keys(old, stage, key), keys(new, stage, key)
        for value in sorted(set(after) - set(before)):
            rows.append({"identifier": after[value], "kind": kind, "value": value, "flags": [flag], "checked_at": now})
    return rows


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    state = load_state(state_path)
    old = previous_run(state_path, state)
    if old is None:
        return UnitResult([{"identifier": state["target"], "kind": "baseline", "value": "first run for this target", "flags": ["baseline"], "checked_at": _utcnow()}])
    return UnitResult(diff_runs(old, _run_dir(state_path, state)))
