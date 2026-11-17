"""Stage 5 — misconfig/CVE template scanning (nuclei), exactly one pass, zero AI tokens.

Output is a raw lead list (`.opencode/rules/scriptkid.md`): the pipeline never
promotes these rows into Observation/Hypothesis/Finding records itself, and
never auto-escalates scan intensity on a rerun
(`.opencode/agent-memory/lead-orchestrator/feedback_recon_agent_scan_intensity.md`).
"""

from __future__ import annotations

from pathlib import Path

from ...checkpoint.state import OUTPUT_FILES, UnitResult, _binary, _chunk_units, _read_snapshot, _run_command

TOOLS = ("nuclei",)


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    live_path = run_dir / OUTPUT_FILES["liveness"]
    live = _read_snapshot(run_dir, OUTPUT_FILES["liveness"]) if live_path.exists() else []
    rows = [row for row in live if isinstance(row, dict) and row.get("live", True) and snapshot_guard.allows(row.get("identifier", ""))]
    if not rows:
        rows = [{"identifier": state["target"]}]
    relative = "inputs/misconfig_scan.jsonl"
    units = _chunk_units(rows, state["chunk_sizes"]["misconfig_scan"])
    return relative, rows, units


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    targets = [item.get("url") or f"https://{item['identifier']}" for item in items]
    lines = _run_command(
        state_path, "misconfig_scan", unit,
        [_binary("nuclei"), "-jsonl", "-severity", "critical,high,medium", "-c", "15", "-rl", "100"],
        input_text="\n".join(targets) + "\n",
    )
    return UnitResult(lines)
