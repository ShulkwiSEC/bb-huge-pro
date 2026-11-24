"""Stage 5 — misconfig/CVE template scanning (nuclei), exactly one pass, zero AI tokens.

Output is a raw lead list (`.opencode/rules/scriptkid.md`): the pipeline never
promotes these rows into Observation/Hypothesis/Finding records itself, and
never auto-escalates scan intensity on a rerun
(`.opencode/agent-memory/lead-orchestrator/feedback_recon_agent_scan_intensity.md`).
"""

from __future__ import annotations

import re
from pathlib import Path

from ...checkpoint.state import OUTPUT_FILES, UnitResult, _binary, _chunk_units, _read_snapshot, _run_command, load_state

TOOLS = ("nuclei",)


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    live_path = run_dir / OUTPUT_FILES["liveness"]
    live = _read_snapshot(run_dir, OUTPUT_FILES["liveness"]) if live_path.exists() else []
    rows = [row for row in live if isinstance(row, dict) and row.get("live", True) and snapshot_guard.allows(row.get("identifier", ""))]
    tech_path = run_dir / OUTPUT_FILES["tech_fingerprint"]  # WhatWeb's view of the same hosts widens the tag set
    extra = {r["identifier"]: r.get("tech") or [] for r in (_read_snapshot(run_dir, OUTPUT_FILES["tech_fingerprint"]) if tech_path.exists() else []) if isinstance(r, dict)}
    rows = [{**row, "tech": [*(row.get("tech") or []), *extra.get(row.get("identifier"), [])]} for row in rows]
    if not rows:
        rows = [{"identifier": state["target"]}]
    relative = "inputs/misconfig_scan.jsonl"
    units = _chunk_units(rows, state["chunk_sizes"]["misconfig_scan"])
    return relative, rows, units


BASE_TAGS = ("exposure", "misconfig", "takeover", "default-login")
_TAG_OK = re.compile(r"^[a-z0-9][a-z0-9._-]{1,30}$")


def tags_for(items: list) -> list[str]:
    """Focus nuclei on what is actually there: a few generic classes plus the products fingerprinted on these hosts."""
    products = {re.split(r"[:/ ]", str(tech).lower())[0] for item in items for tech in (item.get("tech") or []) if isinstance(item, dict)}
    return [*BASE_TAGS, *sorted(tag for tag in products if _TAG_OK.match(tag) and tag not in BASE_TAGS)[:15]]


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    targets = [item.get("url") or f"https://{item['identifier']}" for item in items]
    rate = int((load_state(state_path).get("policy", {}).get("misconfig_scan") or {}).get("rate") or 10)
    lines = _run_command(
        state_path, "misconfig_scan", unit,
        [_binary("nuclei"), "-jsonl", "-silent", "-duc", "-ni", "-severity", "critical,high,medium", "-tags", ",".join(tags_for(items)),
         "-c", "5", "-rl", str(max(rate, 1)), "-timeout", "10", "-retries", "1"],
        input_text="\n".join(targets) + "\n", timeout=max(1800, 120 * len(targets)),
    )
    return UnitResult(lines)
