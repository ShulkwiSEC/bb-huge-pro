"""Stage 7 - directory brute force with dirb and its common.txt wordlist (zero AI tokens).

Active and noisy by nature (4,614 requests per host), so it is policy-gated like port_scan: skipped unless the
program rules explicitly allow scanning, and then paced by the policy rate (at most 5 rps). One host per unit,
non-recursive, a capped number of hosts per run (`BB_DIRB_MAX_HOSTS`, default 10).
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import OUTPUT_FILES, UnitFailure, UnitResult, _binary, _chunk_units, _read_snapshot, _run_command, _utcnow, load_state

TOOLS = ("dirb",)
DEFAULT_WORDLIST = "/usr/share/dirb/wordlists/common.txt"
DEFAULT_RATE = 2.0
_HIT = re.compile(r"^\+ (?P<url>\S+) \(CODE:(?P<code>\d+)\|SIZE:(?P<size>-?\d+)\)")
_DIR = re.compile(r"^==> DIRECTORY: (?P<url>\S+)")


def _wordlist() -> str:
    return os.environ.get("BB_DIRB_WORDLIST", DEFAULT_WORDLIST)


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    path = run_dir / OUTPUT_FILES["liveness"]
    liveness = _read_snapshot(run_dir, OUTPUT_FILES["liveness"]) if path.exists() else []
    by_host: dict[str, dict] = {}
    for row in sorted((r for r in liveness if isinstance(r, dict) and r.get("live", True) and r.get("url")), key=lambda r: r["identifier"]):
        if snapshot_guard.allows(row["identifier"]):
            by_host.setdefault(row["identifier"], {"identifier": row["identifier"], "url": row["url"].rstrip("/") + "/"})
    rows = list(by_host.values())[: int(os.environ.get("BB_DIRB_MAX_HOSTS", "10"))]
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
    rows = []
    for item in items:
        with tempfile.TemporaryDirectory(prefix="bbh-") as temp:  # outside .parts: theHarvester writes nothing inside dot-directories
            out = Path(temp) / "dirb.txt"
            command = [_binary("dirb"), item["url"], _wordlist(), "-r", "-S", "-w", "-N", "404", "-z", str(delay_ms), "-o", str(out)]
            try:
                _run_command(state_path, "dir_bruteforce", unit, command, timeout=int(words * (delay_ms / 1000 + 1.0)) + 300)
            except UnitFailure as failure:
                if failure.retryable or not out.exists():
                    raise  # a timeout/throttle retries the host; a hard failure with no output fails the unit
            rows += parse_dirb(out.read_text(encoding="utf-8", errors="replace") if out.exists() else "", item["identifier"])
    return UnitResult(rows)
