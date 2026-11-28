"""Stage 7 - directory brute force with dirb and its common.txt wordlist (zero AI tokens).

Active and noisy by nature (4,614 requests per host), so it is policy-gated like port_scan: skipped unless the
program rules explicitly allow scanning, and then paced by the policy rate (at most 5 rps). One host per unit,
non-recursive, a capped number of hosts per run (`BB_DIRB_MAX_HOSTS`, default 10).
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _chunk_units, _run_command, _run_dir, _utcnow, load_state
from ..historical.handoff import check_stop, web_targets

TOOLS = ("dirb",)
DEFAULT_WORDLIST = "/usr/share/dirb/wordlists/common.txt"
DEFAULT_RATE = 2.0
_HIT = re.compile(r"^\+ (?P<url>\S+) \(CODE:(?P<code>\d+)\|SIZE:(?P<size>-?\d+)\)")
_DIR = re.compile(r"^==> DIRECTORY: (?P<url>\S+)")


def _wordlist() -> str:
    return os.environ.get("BB_DIRB_WORDLIST", DEFAULT_WORDLIST)


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    # best live web origins first (2xx, auth walls, redirects; main ports before alt ports), not the first N alphabetically
    targets = web_targets(run_dir, snapshot_guard, cap=int(os.environ.get("BB_DIRB_MAX_HOSTS", "10")))
    rows = [{"identifier": t["identifier"], "url": t["url"].rstrip("/") + "/"} for t in targets]
    return "inputs/dir_bruteforce.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["dir_bruteforce"], source="dirb")


def parse_dirb(text: str, identifier: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        hit, folder = _HIT.match(line.strip()), _DIR.match(line.strip())
        match = hit or folder
        if not match:
            continue
        url = match.group("url")
        parsed = urlparse(url)
        rows.append({"identifier": identifier, "url": url, "path": parsed.path or "/", "protocol": parsed.scheme or "https",
                     "status": int(hit.group("code")) if hit else None, "size": int(hit.group("size")) if hit else None,
                     "directory": bool(folder), "discovered_by": "dirb", "found_at": _utcnow()})
    return rows


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rate = float((load_state(state_path).get("policy", {}).get("dir_bruteforce") or {}).get("rate") or DEFAULT_RATE)
    delay_ms = max(int(1000 / rate), 1)
    words = sum(1 for _ in open(_wordlist(), encoding="utf-8", errors="replace")) if Path(_wordlist()).is_file() else 5000
    raw = _run_dir(state_path) / "logs" / "dir_bruteforce"  # durable: partial dirb output survives a kill or crash
    raw.mkdir(parents=True, exist_ok=True)
    rows = []
    for item in items:
        check_stop(state_path)
        out = raw / (re.sub(r"[^A-Za-z0-9.-]+", "_", urlparse(item["url"]).netloc) + ".dirb.txt")
        out.unlink(missing_ok=True)
        command = [_binary("dirb"), item["url"], _wordlist(), "-r", "-S", "-w", "-N", "404", "-z", str(delay_ms), "-o", str(out)]
        try:
            _run_command(state_path, "dir_bruteforce", unit, command, timeout=int(words * (delay_ms / 1000 + 1.0)) + 300)
        except UnitFailure as failure:  # an operator stop is OperatorStop (not a UnitFailure) and propagates
            if failure.retryable or not out.exists():
                raise  # a timeout/throttle retries the host; a hard failure with no output fails the unit
        rows += parse_dirb(out.read_text(encoding="utf-8", errors="replace") if out.exists() else "", item["identifier"])
    return UnitResult(rows)
