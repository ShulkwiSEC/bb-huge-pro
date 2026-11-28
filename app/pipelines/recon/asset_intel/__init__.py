"""Stage — extra asset intelligence on hosts the liveness stage already found live (all in-scope, low volume).

  wafw00f   one request per host: which WAF/CDN sits in front (tunes how hard later stages may push)
  tlsx      TLS handshake per host: certificate SAN/CN names, a classic source of hidden sibling hosts
  asnmap    ASN / organisation / CIDR of each resolved IP: scope-expansion leads, never scanned here
  favicon   hosts that share a favicon hash: same product or same owner (local, reads liveness rows)
  shodan    passive lookup of each IP, only when a Shodan API key is configured
"""

from __future__ import annotations

import json
import os
import tempfile
from collections import defaultdict
from pathlib import Path

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _run_command, _utcnow
from .._common import jsonl, source_units
from ..liveness.handoff import stop_check, web_targets

TOOLS = ("wafw00f", "tlsx", "asnmap", "shodan")
SOURCES = ("wafw00f", "tlsx", "asnmap", "favicon", "shodan")


def _shodan_ready() -> bool:
    return bool(_binary("shodan")) and (bool(os.environ.get("SHODAN_API_KEY")) or (Path.home() / ".config" / "shodan" / "api_key").is_file()
                                        or (Path.home() / ".shodan" / "api_key").is_file())


def _hosts(run_dir: Path, guard) -> list[dict]:
    """One {identifier, url, ips, favicon} row per live in-scope host, from this run's liveness (+ port_scan) only; never invents a host."""
    by_host: dict[str, dict] = {}
    for target in web_targets(run_dir, guard):
        row = by_host.setdefault(target["identifier"], {"identifier": target["identifier"], "url": target["url"], "ips": [], "favicon": target["favicon"]})
        row["ips"] = sorted({*row["ips"], *target["ips"]})
        row["favicon"] = row["favicon"] or target["favicon"]
    return list(by_host.values())


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    rows = _hosts(run_dir, snapshot_guard)
    sources = [s for s in SOURCES if s != "shodan" or _shodan_ready()]
    # favicon clustering reads every row at once, so it is a single unit over the whole list
    units = source_units(rows, state["chunk_sizes"]["asset_intel"], [s for s in sources if s != "favicon"])
    if "favicon" in sources and rows:
        units.append({**source_units(rows, max(len(rows), 1), ["favicon"])[0], "seq": len(units) + 1, "id": "favicon:1"})
    return "inputs/asset_intel.jsonl", rows, units


def parse_waf(data, host: str) -> list[dict]:
    rows = []
    for item in data if isinstance(data, list) else []:
        if item.get("detected") and item.get("firewall") and item["firewall"].lower() != "none":
            rows.append({"identifier": host, "kind": "waf", "value": item["firewall"], "manufacturer": item.get("manufacturer"),
                         "flags": [f"waf:{item['firewall']}"], "checked_at": _utcnow()})
    return rows


def favicon_clusters(live: list[dict]) -> list[dict]:  # rows need identifier + favicon (and `live`, default True)
    groups: dict[str, set[str]] = defaultdict(set)
    for row in live:
        if row.get("favicon") and row.get("live", True):
            groups[str(row["favicon"])].add(row["identifier"])
    return [{"identifier": sorted(hosts)[0], "kind": "favicon_cluster", "value": favicon, "hosts": sorted(hosts),
             "flags": ["shared-favicon"], "checked_at": _utcnow()} for favicon, hosts in sorted(groups.items()) if len(hosts) >= 2]


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    source, now, rows = unit["source"], _utcnow(), []
    if source == "favicon":
        return UnitResult(favicon_clusters(items))  # the unit's own (scoped) items, never a fresh unscoped read of liveness
    if source == "wafw00f":
        failed: list[UnitFailure] = []
        for item in items:
            stop_check(state_path)
            with tempfile.TemporaryDirectory(prefix="bbh-") as temp:
                out = Path(temp) / "waf.json"
                try:
                    _run_command(state_path, "asset_intel", unit, [_binary("wafw00f"), "-f", "json", "-o", str(out), item["url"]], timeout=90)
                except UnitFailure as failure:
                    stop_check(state_path)  # an operator kill must stop the loop, not count as one bad host
                    if not out.exists():
                        failed.append(failure)
                if out.exists():
                    try:
                        rows += parse_waf(json.loads(out.read_text(encoding="utf-8")), item["identifier"])
                    except json.JSONDecodeError:
                        pass
        if failed and len(failed) == len(items):  # one bad host must not fail (and re-run) the whole chunk; every host failing is a real failure
            raise failed[-1]
        return UnitResult(rows, warnings=[f"wafw00f failed on {len(failed)} of {len(items)} host(s): {failed[-1]}"] if failed else [])
    if source == "tlsx":
        lines = _run_command(state_path, "asset_intel", unit, [_binary("tlsx"), "-silent", "-json", "-san", "-cn", "-timeout", "8", "-c", "5"],
                             input_text="\n".join(i["identifier"] for i in items) + "\n", timeout=max(300, 20 * len(items)))
        for data in jsonl(lines):
            host = str(data.get("host") or data.get("input") or "").lower()
            for name in sorted({*(data.get("subject_an") or []), data.get("subject_cn") or ""} - {""}):
                name = name.lstrip("*.").lower()
                if host and name and name != host:
                    rows.append({"identifier": host, "kind": "cert_name", "value": name, "flags": ["cert-san"], "checked_at": now})
        return UnitResult(rows)
    ips = {ip: item["identifier"] for item in items for ip in item.get("ips", [])}
    if source == "asnmap":
        if ips:
            lines = _run_command(state_path, "asset_intel", unit, [_binary("asnmap"), "-silent", "-json"], input_text="\n".join(sorted(ips)) + "\n", timeout=180)
            for data in jsonl(lines):
                host = ips.get(data.get("input") or "")
                if host:
                    rows.append({"identifier": host, "kind": "asn", "value": f"AS{data.get('as_number', '')}".replace("ASAS", "AS"), "org": data.get("as_name"),
                                 "cidr": data.get("as_range"), "country": data.get("as_country"), "flags": ["asn-lead"], "checked_at": now})
        return UnitResult(rows)
    for ip, host in sorted(ips.items()):  # shodan, passive: contacts Shodan, never the target
        stop_check(state_path)
        try:
            lines = _run_command(state_path, "asset_intel", unit, [_binary("shodan"), "host", ip], timeout=60)
        except UnitFailure:
            stop_check(state_path)  # a kill-raised failure must end the loop, not become a skipped IP (Shodan "no information" is a normal skip)
            continue
        rows.append({"identifier": host, "kind": "shodan", "value": ip, "summary": lines[:25], "flags": ["shodan"], "checked_at": now})
    return UnitResult(rows)
