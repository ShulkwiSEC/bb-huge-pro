"""Stage — content and virtual-host fuzzing with ffuf (the modern replacement for dirb; both stay).

Policy-gated like dir_bruteforce: skipped unless the program rules explicitly allow scanning, then paced at the
policy rate. `-ac` auto-calibration drops the wildcard/soft-404 noise that makes dirb output unusable, and only
rows ffuf kept after calibration are written.

  dirs   ffuf <host>/FUZZ over a small wordlist, a capped number of hosts per run (BB_FFUF_MAX_HOSTS, default 10)
  vhost  ffuf with `Host: FUZZ.<target>` against one URL per distinct IP: internal apps behind the same front door
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _run_command, _utcnow
from .._common import rate_of, source_units
from ..historical.handoff import check_stop, path_hints, rows as upstream_rows, web_targets

TOOLS = ("ffuf",)
DIR_WORDLIST = "/usr/share/seclists/Discovery/Web-Content/raft-small-words.txt"
VHOST_WORDLIST = "/usr/share/seclists/Discovery/DNS/subdomains-top1million-5000.txt"
MATCH_CODES = "200,204,301,302,307,401,403,405,500"
# extra words per detected stack (lowercase substring of a tech name); the generic list covers the rest
TECH_WORDS = {"php": ["admin.php", "config.php", "info.php", "phpinfo.php", "wp-config.php.bak"], "wordpress": ["wp-admin", "wp-json", "xmlrpc.php"],
              "spring": ["actuator", "actuator/env", "heapdump"], "java": ["WEB-INF/web.xml", "manager/html"], "asp": ["web.config", "elmah.axd", "trace.axd"],
              "express": ["api-docs", "graphql", ".env"], "node": ["api-docs", "graphql", ".env"], "django": ["admin", "static/admin"], "laravel": ["telescope", "horizon", ".env"]}
SEED_CAP = 200


def _root_of(host: str, target: str) -> str:
    """Domain whose subdomains the vhost fuzz guesses: the program target, or the host's own registered domain when it is outside it."""
    if host == target or host.endswith("." + target) or not re.search(r"[a-z]", host):
        return target
    return ".".join(host.split(".")[-2:])  # ponytail: no public-suffix list


def seed_words(host: dict, paths: list[str], found: set[str]) -> list[str]:
    """Words for this host only: first path segments seen by historical_urls plus stack words, minus what dir_bruteforce already found."""
    words = {p.strip("/").split("/")[0] for p in paths if p.strip("/")}
    for name, extra in TECH_WORDS.items():
        if any(name in t.lower() for t in host.get("tech") or []):
            words.update(extra)
    return sorted(w for w in words if w and len(w) < 60 and "?" not in w and "/" + w not in found)[:SEED_CAP]


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    hosts = web_targets(run_dir, snapshot_guard, cap=int(os.environ.get("BB_FFUF_MAX_HOSTS", "10")))
    hints = path_hints(run_dir, snapshot_guard)
    found = {str(r.get("path")).rstrip("/") for r in upstream_rows(run_dir, "dir_bruteforce") if r.get("status") in (200, 204, 301, 302, 307, 401, 403)}
    seen_ips: set[str] = set()
    rows = []
    for host in hosts:
        ip = next((i for i in host.get("ips") or [] if i not in seen_ips), None)
        # vhost fuzzing only against origin IPs: a CDN front door answers for every Host header
        vhost = bool(ip and not host.get("cdn"))
        rows.append({"identifier": host["identifier"], "url": host["url"].rstrip("/"), "vhost": vhost, "root": _root_of(host["identifier"], state["target"]),
                     "seed": seed_words(host, hints.get(host["identifier"], []), found)})
        seen_ips.update(host.get("ips") or [])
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


def _wordlist(path: str, seed: list[str], temp: Path) -> tuple[str, int]:
    """(wordlist path, word count): the stock list, with the per-host seed words prepended when there are any."""
    if not Path(path).is_file():
        raise UnitFailure(f"wordlist not found: {path} (install seclists)")
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    if not seed:
        return path, len(lines)
    merged = temp / "words.txt"
    merged.write_text("\n".join([*seed, *lines]) + "\n", encoding="utf-8")
    return str(merged), len(seed) + len(lines)


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rate = max(int(rate_of(state_path, "content_fuzz", 5)), 1)
    kind = unit["source"]
    rows = []
    for item in items:
        check_stop(state_path)
        if kind == "vhost" and not item["vhost"]:
            continue
        with tempfile.TemporaryDirectory(prefix="bbh-") as temp:
            out = Path(temp) / "ffuf.json"
            wordlist, words = _wordlist(DIR_WORDLIST if kind == "dirs" else VHOST_WORDLIST, item.get("seed") or [] if kind == "dirs" else [], Path(temp))
            common = [_binary("ffuf"), "-s", "-ac", "-rate", str(rate), "-t", "10", "-timeout", "10", "-mc", MATCH_CODES, "-of", "json", "-o", str(out)]
            command = (common + ["-w", wordlist, "-u", item["url"] + "/FUZZ", "-r"] if kind == "dirs" else
                       common + ["-w", wordlist, "-u", item["url"] + "/", "-H", f"Host: FUZZ.{item['root']}"])
            try:
                _run_command(state_path, "content_fuzz", unit, command, timeout=int(words / rate) + 300)
            except UnitFailure as failure:  # an operator stop is OperatorStop (not a UnitFailure) and propagates
                if failure.retryable or not out.exists():
                    raise
            if out.exists():
                try:
                    rows += parse_ffuf(json.loads(out.read_text(encoding="utf-8")), item["identifier"], kind, item["root"])
                except json.JSONDecodeError:
                    pass
    return UnitResult(rows)
