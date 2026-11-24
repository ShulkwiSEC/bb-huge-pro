"""Deterministic recon-run summary notes for the Graphify/Obsidian vault (spec 03).

Graph indexing is part of the zero-AI backbone: this formatter reads only the
committed state/JSONL a run already produced and writes one Markdown note. It
never calls an LLM, so `memory/rebuild.sh` and this note both work with every
AI provider unavailable.
"""

from __future__ import annotations

import json
from pathlib import Path

from ...checkpoint import _run_dir, load_state

STAGE_LABELS = {
    "discovery": "subdomains",
    "liveness": "live_hosts",
    "historical_urls": "urls",
    "js_secret_mining": "js_secret_candidates",
    "misconfig_scan": "nuclei_findings",
    "fuzz_bypass": "bypass_findings",
    "takeover_scan": "takeover_findings",
    "source_leaks": "source_leaks",
    "api_discovery": "api_endpoints",
    "vuln_probes": "probe_findings",
    "change_monitor": "changes",
    "js_deep": "js_deep_findings",
    "static_files": "static_files",
}


def _counts(state: dict, run_dir: Path | None = None) -> dict:
    counts = {label: state["stages"][stage]["count"] for stage, label in STAGE_LABELS.items() if stage in state["stages"]}
    path = run_dir / "liveness.jsonl" if run_dir else None
    if path and path.is_file():  # liveness.jsonl also holds the dead/unresolved rows
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        counts["live_hosts"] = sum(1 for row in rows if row.get("live", True))
    return counts


def _technologies(run_dir: Path) -> list[str]:
    path = run_dir / "liveness.jsonl"
    if not path.is_file():
        return []
    techs: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        techs.update(row.get("tech") or [])
    return sorted(techs)


def write_run_summary(vault_root: str | Path, program_slug: str, state_path: str | Path) -> Path:
    """Write/overwrite `memory/programs/<slug>/recon/<run_id>-summary.md`. Idempotent, zero AI."""
    state = load_state(state_path)
    run_dir = _run_dir(Path(state_path), state)
    notes_dir = Path(vault_root) / "memory" / "programs" / program_slug / "recon"
    notes_dir.mkdir(parents=True, exist_ok=True)
    note_path = notes_dir / f"{state['run_id']}-summary.md"

    counts = _counts(state, run_dir)
    technologies = _technologies(run_dir)
    stages_completed = [name for name, detail in state["stages"].items() if detail["status"] == "completed"]

    front_matter = {
        "type": "recon-run-summary",
        "id": f"recon-run:{program_slug}:{state['run_id']}",
        "program": program_slug,
        "run_id": state["run_id"],
        "target": state["target"],
        "status": state["status"],
        "state_seq": state["state_seq"],
        "scope_snapshot_sha256": state["scope_snapshot_sha256"],
        "stages_completed": stages_completed,
        "counts": counts,
    }
    lines = ["---"]
    lines.extend(f"{key}: {json.dumps(value)}" for key, value in front_matter.items())
    lines.append("---")
    lines.append("")
    lines.append(f"# Recon run: {state['target']} ({state['started_at'][:10]})")
    lines.append("")
    lines.append(
        f"{counts['subdomains']} subdomains, {counts['live_hosts']} live hosts, {counts['urls']} URLs, "
        f"{counts['js_secret_candidates']} unverified JS secret candidates"
        + (f", {counts['nuclei_findings']} nuclei leads (single pass, none yet manually verified)." if "nuclei_findings" in counts else ".")
    )
    if technologies:
        lines.append("")
        lines.append("Technologies: " + " ".join(f"[[{tech}]]" for tech in technologies))
    lines.append("")
    lines.append(
        f"Raw artifacts: `programs/{program_slug}/{run_dir.parent.name}/{state['run_id']}/` "
        "(discovery.jsonl, liveness.jsonl, ports.jsonl, urls.jsonl, js-findings.jsonl, misconfig.jsonl when run)."
    )
    note_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return note_path
