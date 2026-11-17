"""Stage 4 — confirm CVE candidates with their own nuclei template, one host at a time (zero AI tokens).

Active: gated by the program's tool policy (skipped unless scanning is explicitly
permitted). Deliberately gentle: only the templates of CVEs that stage 3 matched to
that host's exact version, concurrency 1, at most 5 requests/second. A host with no
template-backed candidate is never touched. Rows say `verified` true (nuclei matched)
or false (template ran, no match).
"""

from __future__ import annotations

import json
from pathlib import Path

from ...checkpoint.state import OUTPUT_FILES, UnitResult, _binary, _chunk_units, _read_snapshot, _run_command, _utcnow, load_state

TOOLS = ("nuclei",)
MAX_RATE = 5  # requests/second, whatever the program policy would otherwise allow


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    path = run_dir / OUTPUT_FILES["cve_match"]
    candidates = _read_snapshot(run_dir, OUTPUT_FILES["cve_match"]) if path.exists() else []
    hosts: dict[str, dict] = {}
    for row in candidates:
        if isinstance(row, dict) and row.get("template") and row.get("url") and snapshot_guard.allows(row["identifier"]):
            host = hosts.setdefault(row["identifier"], {"identifier": row["identifier"], "url": row["url"], "cves": {}})
            host["cves"][row["cve"]] = row["template"]
    rows = [{**host, "cves": [{"cve": cve, "template": tpl} for cve, tpl in sorted(host["cves"].items())]} for host in sorted(hosts.values(), key=lambda h: h["identifier"])]
    return "inputs/cve_verify.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["cve_verify"], source="nuclei")


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rate = min(int((load_state(state_path).get("policy", {}).get("cve_verify") or {}).get("rate") or MAX_RATE), MAX_RATE)
    rows = []
    for item in items:
        command = [_binary("nuclei"), "-u", item["url"], "-jsonl", "-silent", "-duc", "-c", "1", "-rl", str(max(rate, 1)), "-timeout", "10", "-retries", "0"]
        for entry in item["cves"]:
            command += ["-t", entry["template"]]
        confirmed = set()
        for line in _run_command(state_path, "cve_verify", unit, command, timeout=900):
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            cve = str(data.get("template-id", "")).upper()
            if cve in {entry["cve"] for entry in item["cves"]}:
                confirmed.add(cve)
                rows.append({"identifier": item["identifier"], "cve": cve, "verified": True, "tested": True, "severity": (data.get("info") or {}).get("severity"),
                             "name": (data.get("info") or {}).get("name"), "matched_at": data.get("matched-at"), "checked_at": _utcnow()})
        rows += [{"identifier": item["identifier"], "cve": entry["cve"], "verified": False, "tested": True, "checked_at": _utcnow()}
                 for entry in item["cves"] if entry["cve"] not in confirmed]
    return UnitResult(rows)
