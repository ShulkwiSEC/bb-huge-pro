"""Stage — what changed since the last finished run of the same target (zero network).

New assets are where untested bugs and first-report advantage live, so the last stage diffs this run's committed outputs
against earlier runs of the same program+target: new subdomains, newly live hosts, new URLs / JS bundles, new open ports, new
findings (CVEs, leaks, secrets, static files, nuclei hits, parameters, bypasses). Each watched stage is compared on its own:
the baseline is the newest earlier run in which THAT stage really completed (a skipped, policy-denied, failed or absent stage
has an empty snapshot that would make every item look new), and a stage that did not complete in this run is not compared.
The first comparison for a stage only records a `baseline` row. Rows are the alert feed; nothing is pushed anywhere from here.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import OUTPUT_FILES, UnitResult, _chunk_units, _run_dir, _utcnow, load_state
from ..param_mining.handoff import stop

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
    ("new_content", "content_fuzz", lambda r: r.get("url"), "new-url"),
    ("new_param", "param_mining", lambda r: f"{r.get('url')}:{','.join(r.get('params') or [])}", "new-param"),
    ("new_static_file", "static_files", lambda r: r.get("url"), "new-finding"),
    ("new_js_finding", "js_deep", lambda r: f"{r.get('kind')}:{r.get('bundle_url') or r.get('value')}:{r.get('rule') or r.get('component') or r.get('project') or ''}", "new-finding"),
    ("new_cve_verified", "cve_verify", lambda r: f"{r.get('identifier')}:{r.get('cve')}" if r.get("verified") else None, "new-finding"),
    ("new_misconfig", "misconfig_scan", lambda r: f"{r.get('template-id')}:{r.get('matched-at') or r.get('host')}" if r.get("template-id") else None, "new-finding"),
    ("new_cloud_asset", "cloud_assets", lambda r: r.get("bucket") or r.get("value"), "new-finding"),
)
OK_STATES = {"completed", "completed_with_errors"}


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    watched = sorted({stage for _, stage, _, _ in WATCHED if stage in state["stages"]})  # the plan decides what can be compared
    rows = [{"identifier": state["target"], "watched": watched}]
    return "inputs/change_monitor.jsonl", rows, _chunk_units(rows, 1, source="diff")


def earlier_runs(state_path: Path, state: dict) -> list[tuple[str, Path, dict]]:
    """Earlier runs of the same program+target, newest first, as (started_at, run_dir, state). Any run status: what matters is per stage."""
    found = []
    for candidate in state_path.parent.glob("*.json"):
        try:
            other = load_state(candidate)
        except Exception:
            continue
        if other["run_id"] != state["run_id"] and other["program_id"] == state["program_id"] and other["target"] == state["target"] and other["started_at"] < state["started_at"]:
            found.append((other["started_at"], _run_dir(candidate, other), other))
    return sorted(found, key=lambda item: item[0], reverse=True)


def previous_run(state_path: Path, state: dict) -> Path | None:
    """Newest earlier finished (completed / completed_with_errors) run directory for the same program+target, else None."""
    return next((run for _, run, other in earlier_runs(state_path, state) if other["status"] in OK_STATES), None)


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
            found[str(value)] = (row.get("identifier") or urlparse(row.get("url") or row.get("matched-at") or "").hostname or str(row.get("host") or row.get("value") or "")).lower()
    return found


def diff_runs(old: Path, new: Path, stages: set[str] | None = None, olds: dict[str, Path] | None = None) -> list[dict]:
    """New items of `new` vs `old` (a per-stage baseline in `olds` wins over it); only the given stages when `stages` is set."""
    now, rows = _utcnow(), []
    for kind, stage, key, flag in WATCHED:
        if stages is not None and stage not in stages:
            continue
        before, after = keys((olds or {}).get(stage, old), stage, key), keys(new, stage, key)
        for value in sorted(set(after) - set(before)):
            rows.append({"identifier": after[value], "kind": kind, "value": value, "flags": [flag], "checked_at": now})
    return rows


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    stop(state_path)
    state = load_state(state_path)
    new = _run_dir(state_path, state)
    current = {stage for _, stage, _, _ in WATCHED if state["stages"].get(stage, {}).get("status") in OK_STATES}
    history = earlier_runs(state_path, state)
    olds: dict[str, Path] = {}  # per stage: newest earlier run where that stage really completed
    for stage in current:
        olds[stage] = next((run for _, run, other in history if other["stages"].get(stage, {}).get("status") in OK_STATES and (run / OUTPUT_FILES[stage]).is_file()), None)
    comparable = {stage for stage, run in olds.items() if run}
    base = lambda value: {"identifier": state["target"], "kind": "baseline", "value": value, "flags": ["baseline"], "checked_at": _utcnow()}  # noqa: E731
    if not comparable:
        return UnitResult([base("first run for this target")])
    # stages that completed here but never before only record a baseline; stages that did not complete here are not compared at all
    return UnitResult([*diff_runs(new, new, comparable, olds), *(base(f"first run with {stage}") for stage in sorted(current - comparable))])
