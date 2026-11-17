"""Stage 3 — port discovery (naabu) + web fingerprint of non-standard ports (httpx), zero AI tokens.

Active stage: gated by the program's tool policy (checkpoint/policy.py). It is
skipped, not run, unless the program rules explicitly allow scanning, and the
rate comes from that verdict. Only already-resolved, in-scope hosts are probed.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from ...checkpoint.state import OUTPUT_FILES, UnitResult, _binary, _chunk_units, _normalize_host, _read_snapshot, _run_command, _utcnow, load_state

TOOLS = ("naabu", "httpx")
STANDARD_WEB = {80, 443}
DEFAULT_RATE = 25  # rps, only used if the policy verdict carried no rate


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    path = run_dir / OUTPUT_FILES["liveness"]
    liveness = _read_snapshot(run_dir, OUTPUT_FILES["liveness"]) if path.exists() else []
    rows = sorted(
        ({"identifier": row["identifier"], "ips": row.get("ips", [])} for row in liveness
         if isinstance(row, dict) and row.get("resolved") and row.get("ips") and snapshot_guard.allows(row["identifier"])),
        key=lambda row: row["identifier"],
    )
    units = _chunk_units(rows, state["chunk_sizes"]["port_scan"], source="naabu")
    return "inputs/port_scan.jsonl", rows, units


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    hosts = sorted({_normalize_host(item["identifier"]) for item in items})
    rate = int((load_state(state_path).get("policy", {}).get("port_scan") or {}).get("rate") or DEFAULT_RATE)
    lines = _run_command(
        state_path, "port_scan", unit,
        [_binary("naabu"), "-silent", "-json", "-top-ports", os.getenv("BB_PORTS_TOP", "100"), "-rate", str(rate),
         "-c", "10", "-s", "c", "-retries", "1", "-exclude-cdn"],
        input_text="\n".join(hosts) + "\n", timeout=1800,
    )
    found: dict[tuple[str, int], dict] = {}
    for line in lines:
        try:
            data = json.loads(line)
            host, port = _normalize_host(data.get("host") or data["ip"]), int(data["port"])
        except (json.JSONDecodeError, KeyError, ValueError):
            continue
        found[(host, port)] = {"identifier": host, "ip": data.get("ip"), "port": port, "protocol": "tcp", "web": None, "checked_at": _utcnow()}
    extra = sorted(f"{host}:{port}" for host, port in found if port not in STANDARD_WEB)
    if extra:
        for line in _run_command(
            state_path, "port_scan", unit,
            [_binary("httpx"), "-silent", "-json", "-sc", "-title", "-td", "-server", "-timeout", "8", "-rl", str(rate), "-threads", "10"],
            input_text="\n".join(extra) + "\n", timeout=1800,
        ):
            try:
                data = json.loads(line)
                key = (_normalize_host(data.get("host") or data.get("input", "")), int(data["port"]))
            except (json.JSONDecodeError, KeyError, ValueError):
                continue
            if key in found and not data.get("failed"):
                found[key]["web"] = {"url": data.get("url"), "status_code": data.get("status_code"), "title": data.get("title"),
                                     "tech": sorted(data.get("tech", [])), "server": data.get("webserver")}
    return UnitResult([found[key] for key in sorted(found)])
