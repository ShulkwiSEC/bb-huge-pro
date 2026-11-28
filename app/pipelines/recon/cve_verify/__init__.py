"""Stage 4 — confirm CVE candidates with their own nuclei template, one host at a time (zero AI tokens).

Active: gated by the program's tool policy (skipped unless scanning is explicitly
permitted). Deliberately gentle: only the templates of CVEs that stage 3 matched to
that host's exact version, concurrency 1, at most 5 requests/second. A host with no
template-backed candidate is never touched. Rows say `verified` true (nuclei matched)
or false (template ran, no match). A candidate whose template is missing is recorded as `tested` false with a `reason`, so
"could not be tested" is never confused with "not run" or "no match".
"""

from __future__ import annotations

import json
from pathlib import Path

from ...checkpoint.state import UnitResult, _binary, _chunk_units, _run_command, _utcnow, load_state
from ..param_mining.handoff import keep_live, live_bases, own_rows, stop

TOOLS = ("nuclei",)
MAX_RATE = 5  # requests/second, whatever the program policy would otherwise allow


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    live = live_bases(run_dir)  # a host that stopped answering since cve_match is not probed
    hosts: dict[str, dict] = {}
    for row in own_rows(run_dir, "cve_match"):
        if row.get("cve") and row.get("url") and keep_live(row["url"], live) and snapshot_guard.allows(row["identifier"]):
            host = hosts.setdefault(row["identifier"], {"identifier": row["identifier"], "url": (live or {}).get(row["identifier"].lower()) or row["url"], "cves": {}, "untestable": set()})
            if row.get("template"):
                host["cves"][row["cve"]] = row["template"]
            else:
                host["untestable"].add(row["cve"])  # no installed nuclei template: reported as tested=false, never probed
    rows = [{**host, "cves": [{"cve": cve, "template": tpl} for cve, tpl in sorted(host["cves"].items())], "untestable": sorted(host["untestable"] - set(host["cves"]))}
            for host in sorted(hosts.values(), key=lambda h: h["identifier"])]
    return "inputs/cve_verify.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["cve_verify"], source="nuclei")


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rate = min(int((load_state(state_path).get("policy", {}).get("cve_verify") or {}).get("rate") or MAX_RATE), MAX_RATE)
    rows = []
    for item in items:
        stop(state_path)
        rows += [{"identifier": item["identifier"], "cve": cve, "verified": False, "tested": False, "reason": "no nuclei template", "checked_at": _utcnow()} for cve in item.get("untestable") or []]
        if not item["cves"]:
            continue  # nothing runnable: the host is never touched
        command = [_binary("nuclei"), "-u", item["url"], "-jsonl", "-silent", "-duc", "-c", "1", "-rl", str(max(rate, 1)), "-timeout", "10", "-retries", "0"]
        for entry in item["cves"]:
            command += ["-t", entry["template"]]
        by_id = {Path(e["template"]).stem.upper(): e["cve"] for e in item["cves"]} | {e["cve"]: e["cve"] for e in item["cves"]}
        confirmed = set()
        for line in _run_command(state_path, "cve_verify", unit, command, timeout=900):
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            info = data.get("info") or {}
            ids = [str(data.get("template-id", "")).upper(), *(str(c).upper() for c in (info.get("classification") or {}).get("cve-id") or [])]  # vendor-slug template ids carry the CVE here
            cve = next((by_id[i] for i in ids if i in by_id), None)
            if cve and cve not in confirmed:
                confirmed.add(cve)
                rows.append({"identifier": item["identifier"], "cve": cve, "verified": True, "tested": True, "severity": info.get("severity"), "name": info.get("name"),
                             "matched_at": data.get("matched-at"), "template": data.get("template-id"), "checked_at": _utcnow()})
        rows += [{"identifier": item["identifier"], "cve": e["cve"], "verified": False, "tested": True, "template": e["template"], "checked_at": _utcnow()}
                 for e in item["cves"] if e["cve"] not in confirmed]
    return UnitResult(rows)
