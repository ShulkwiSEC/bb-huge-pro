"""Stage — subdomain takeover check (subzy) on hosts that point at a third-party service via CNAME.

One GET per candidate (subzy fingerprints the provider's "unclaimed" page), so it is policy-gated like nuclei:
skipped unless the program rules allow scanning. Only subzy's own `vulnerable` verdict is kept.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from ...checkpoint.state import UnitResult, _binary, _chunk_units, _run_command, _utcnow
from .._common import rate_of
from ..liveness import TAKEOVER_SUFFIXES
from ..liveness.handoff import own_rows

TOOLS = ("subzy",)


def candidate(row: dict, target: str = "") -> bool:
    """A CNAME that can dangle: unresolved/unreachable (NXDOMAIN behind a CNAME is THE takeover case), flagged by liveness,
    pointing at a known takeover-prone service, or an off-domain CNAME answering 404/410."""
    cnames = [str(c).rstrip(".").lower() for c in row.get("cname") or []]
    if not cnames:
        return False
    if not row.get("resolved", True) or not row.get("live", True):
        return True
    if any(str(f).startswith("takeover-candidate:") for f in row.get("flags") or []) or any(c.endswith(tuple(TAKEOVER_SUFFIXES)) for c in cnames):
        return True
    return row.get("status_code") in (404, 410) and any(target and not (c == target or c.endswith("." + target)) for c in cnames)


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    rows = sorted(({"identifier": r["identifier"], "cname": r["cname"], "dangling": not r.get("resolved", True)} for r in own_rows(run_dir, "liveness")
                   if candidate(r, state.get("target", "")) and snapshot_guard.allows(r.get("identifier", ""))),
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
        if not out.exists():  # subzy exited 0 (a crash raises above) and, with --vuln, writes nothing when no host is vulnerable
            return UnitResult([])
        return UnitResult(parse_subzy(out.read_text(encoding="utf-8", errors="replace"), {i["identifier"]: i["cname"] for i in items}))
