"""Stage — subdomain takeover check (subzy) on hosts that point at a third-party service via CNAME.

One GET per candidate (subzy fingerprints the provider's "unclaimed" page), so it is policy-gated like nuclei:
skipped unless the program rules allow scanning. Only subzy's own `vulnerable` verdict is kept.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _chunk_units, _run_command, _utcnow
from .._common import rate_of, rows_of

TOOLS = ("subzy",)


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    rows = sorted(({"identifier": r["identifier"], "cname": r["cname"]} for r in rows_of(run_dir, "liveness")
                   if r.get("cname") and r.get("resolved", True) and snapshot_guard.allows(r.get("identifier", ""))),
                  key=lambda r: r["identifier"])
    return "inputs/takeover_scan.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["takeover_scan"], source="subzy")


def parse_subzy(text: str, cnames: dict[str, list[str]]) -> list[dict]:
    try:
        data = json.loads(text) or []
    except json.JSONDecodeError:
        return []
    rows = []
    for item in data if isinstance(data, list) else []:
        host = str(item.get("subdomain") or "").lower()
        if host and str(item.get("status", "")).lower() == "vulnerable":
            rows.append({"identifier": host, "service": item.get("engine"), "cname": cnames.get(host, []), "verdict": "vulnerable",
                         "evidence": str(item.get("discussion") or item.get("documentation") or "")[:300],
                         "flags": [f"takeover:{item.get('engine')}"], "checked_at": _utcnow()})
    return rows


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rate = rate_of(state_path, "takeover_scan", 5)
    with tempfile.TemporaryDirectory(prefix="bbh-") as temp:
        targets, out = Path(temp) / "targets.txt", Path(temp) / "subzy.json"
        targets.write_text("\n".join(item["identifier"] for item in items) + "\n", encoding="utf-8")
        _run_command(state_path, "takeover_scan", unit,
                     [_binary("subzy"), "run", "--targets", str(targets), "--concurrency", str(max(1, min(int(rate), 10))), "--timeout", "10",
                      "--hide_fails", "--vuln", "--output", str(out)], timeout=max(300, 15 * len(items)))
        if not out.exists():
            raise UnitFailure("subzy wrote no output")
        return UnitResult(parse_subzy(out.read_text(encoding="utf-8", errors="replace"), {i["identifier"]: i["cname"] for i in items}))
