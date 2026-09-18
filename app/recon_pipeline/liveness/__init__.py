"""Stage 2 — DNS resolution + live-host probing (dnsx/httpx), zero AI tokens."""

from __future__ import annotations

import json
from pathlib import Path

from ..checkpoint.state import OUTPUT_FILES, UnitResult, _binary, _chunk_units, _normalize_host, _read_snapshot, _run_command, _utcnow

TOOLS = ("dnsx", "httpx")


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    discovery = _read_snapshot(run_dir, OUTPUT_FILES["discovery"])
    rows = sorted({
        row["value"] for row in discovery
        if isinstance(row, dict) and row.get("category") == "subdomain" and snapshot_guard.allows(row["value"])
    })
    relative = "inputs/liveness.txt"
    units = _chunk_units(rows, state["chunk_sizes"]["liveness"])
    return relative, rows, units


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    text = "\n".join(str(item) for item in items) + "\n"
    dns_lines = _run_command(
        state_path, "liveness", unit,
        [_binary("dnsx"), "-silent", "-a", "-resp"], input_text=text,
    )
    resolved = sorted({_normalize_host(line.split()[0]) for line in dns_lines if line.split()})
    if not resolved:
        return UnitResult()
    http_lines = _run_command(
        state_path, "liveness", unit,
        [_binary("httpx"), "-silent", "-sc", "-title", "-tech-detect", "-json", "-threads", "50"],
        input_text="\n".join(resolved) + "\n",
    )
    rows = []
    for line in http_lines:
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        host = _normalize_host(data.get("host") or data.get("input") or data.get("url", ""))
        if host:
            rows.append({
                "identifier": host,
                "url": data.get("url"),
                "status_code": data.get("status_code"),
                "title": data.get("title"),
                "tech": sorted(data.get("tech", [])),
                "kind": "subdomain",
                "checked_at": _utcnow(),
            })
    return UnitResult(rows)
