"""Stage 1 — subdomain discovery (subfinder/amass/assetfinder/chaos), zero AI tokens."""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import quote

from ...checkpoint.state import (
    UnitResult,
    _binary,
    _chunk_units,
    _http_text,
    _normalize_host,
    _run_command,
    _utcnow,
)

TOOLS = ("subfinder", "amass", "assetfinder")


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    target = state["target"]
    rows: list[str] = [target]
    relative = "inputs/discovery.txt"
    units = []
    sources = ["subfinder", "amass", "assetfinder"] + (["chaos"] if os.getenv("CHAOS_API_KEY") else [])
    for seq, source in enumerate(sources, 1):
        units.append({
            **_chunk_units(rows, 1, source=source)[0],
            "seq": seq,
            "id": f"{source}:{target}",
        })
    return relative, rows, units


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    target = str(items[0])
    source = unit["source"]
    commands = {
        # both tools stop on their own after 8 min and print what they have, instead of hitting our 10 min kill
        "subfinder": [_binary("subfinder"), "-d", target, "-all", "-silent", "-max-time", "8"],
        "amass": [_binary("amass"), "enum", "-passive", "-d", target, "-timeout", "8"],
        "assetfinder": [_binary("assetfinder"), "--subs-only", target],
    }
    if source == "chaos":
        text = _http_text(
            f"https://dns.projectdiscovery.io/dns/{quote(target)}/subdomains",
            headers={"Authorization": os.environ["CHAOS_API_KEY"]},
        )
        data = json.loads(text)
        values = [f"{sub}.{target}" for sub in data.get("subdomains", [])]
    else:
        values = _run_command(state_path, "discovery", unit, commands[source], timeout=900)
    now = _utcnow()
    return UnitResult([
        {"category": "subdomain", "value": _normalize_host(value), "source": source, "discovered_at": now}
        for value in values if _normalize_host(value)
    ])
