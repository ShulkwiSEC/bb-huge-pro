"""Stage — content and virtual-host fuzzing with ffuf (the modern replacement for dirb; both stay).

Policy-gated like dir_bruteforce: skipped unless the program rules explicitly allow scanning, then paced at the
policy rate. `-ac` auto-calibration drops the wildcard/soft-404 noise that makes dirb output unusable, and only
rows ffuf kept after calibration are written.

  dirs   ffuf <host>/FUZZ over a small wordlist, a capped number of hosts per run (BB_FFUF_MAX_HOSTS, default 10)
  vhost  ffuf with `Host: FUZZ.<target>` against one URL per distinct IP: internal apps behind the same front door
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _run_command, _utcnow
from .._common import jsonl, live_hosts, rate_of, source_units

TOOLS = ("ffuf",)
DIR_WORDLIST = "/usr/share/seclists/Discovery/Web-Content/raft-small-words.txt"
VHOST_WORDLIST = "/usr/share/seclists/Discovery/DNS/subdomains-top1million-5000.txt"
MATCH_CODES = "200,204,301,302,307,401,403,405,500"


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    hosts = live_hosts(run_dir, snapshot_guard, cap=int(os.environ.get("BB_FFUF_MAX_HOSTS", "10")))
    seen_ips: set[str] = set()
    rows = []
    for host in hosts:
        ip = (host.get("ips") or [None])[0]
        rows.append({"identifier": host["identifier"], "url": host["url"].rstrip("/"), "vhost": bool(ip and ip not in seen_ips), "root": state["target"]})
        if ip:
            seen_ips.add(ip)
    return "inputs/content_fuzz.jsonl", rows, source_units(rows, state["chunk_sizes"]["content_fuzz"], ["dirs", "vhost"]) if rows else []


def parse_ffuf(data: dict, identifier: str, kind: str, base: str) -> list[dict]:
    rows = []
    for hit in data.get("results") or []:
        if kind == "dirs":
            url, path = hit.get("url"), "/" + str((hit.get("input") or {}).get("FUZZ", "")).lstrip("/")
            vhost = None
        else:
            vhost = f"{(hit.get('input') or {}).get('FUZZ', '')}.{base}".lower()
            url, path = base and hit.get("url"), "/"
        if not url:
            continue
        rows.append({"identifier": identifier, "kind": kind, "url": url, "path": path, "vhost": vhost, "status": hit.get("status"),
                     "size": hit.get("length"), "words": hit.get("words"), "protocol": urlparse(url).scheme or "https",
                     "discovered_by": "ffuf", "found_at": _utcnow()})
    return rows


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rate = max(int(rate_of(state_path, "content_fuzz", 5)), 1)
    kind = unit["source"]
    rows = []
    for item in items:
        if kind == "vhost" and not item["vhost"]:
            continue
        with tempfile.TemporaryDirectory(prefix="bbh-") as temp:
            out = Path(temp) / "ffuf.json"
            common = [_binary("ffuf"), "-s", "-ac", "-rate", str(rate), "-t", "10", "-timeout", "10", "-mc", MATCH_CODES, "-of", "json", "-o", str(out)]
            command = (common + ["-w", DIR_WORDLIST, "-u", item["url"] + "/FUZZ", "-r"] if kind == "dirs" else
                       common + ["-w", VHOST_WORDLIST, "-u", item["url"] + "/", "-H", f"Host: FUZZ.{item['root']}"])
            words = sum(1 for _ in open(DIR_WORDLIST if kind == "dirs" else VHOST_WORDLIST, encoding="utf-8", errors="replace"))
            try:
                _run_command(state_path, "content_fuzz", unit, command, timeout=int(words / rate) + 300)
            except UnitFailure as failure:
                if failure.retryable or not out.exists():
                    raise
            if out.exists():
                import json
                try:
                    rows += parse_ffuf(json.loads(out.read_text(encoding="utf-8")), item["identifier"], kind, item["root"])
                except json.JSONDecodeError:
                    pass
    return UnitResult(rows)
