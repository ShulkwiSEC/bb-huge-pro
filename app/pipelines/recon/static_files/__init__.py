"""Stage — sensitive static files: backups, dumps, archives, logs, keys, config and source maps that are really being served.

Candidates come from URLs earlier stages already collected (archives, crawlers, brute force, JS): anything ending in a risky
extension, plus backup-name variants of known script/config files (`app.php.bak`, `web.config~`, ...). Old URLs are usually dead, so
each one is requested once and kept only with content proof: an archive/SQLite/PEM magic, a SQL dump, KEY=VALUE lines, raw `<?php`
served as text, a log with stack traces. An HTML page or a plain 200 proves nothing. Policy-gated (pseudo-tool `staticprobe`).
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import UnitResult, _chunk_units, _utcnow
from .._common import fetch, rate_of
from ..param_mining.handoff import archive_url, balanced, keep_live, live_bases, own_rows, stop

TOOLS: tuple = ()  # stdlib only
SENSITIVE_EXT = (".bak", ".old", ".orig", ".save", ".sql", ".sqlite", ".sqlite3", ".db", ".zip", ".tar", ".tgz", ".tar.gz", ".gz", ".7z", ".rar",
                 ".log", ".swp", ".env", ".ini", ".conf", ".config", ".yml", ".yaml", ".pem", ".key", ".p12", ".pfx", ".htpasswd", ".dump", ".backup", ".map", ".csv", ".xlsx")
CODE_EXT = (".php", ".asp", ".aspx", ".jsp", ".config", ".js", ".html", ".env")
FRONT_EXT = (".js", ".html")  # backup variants of these are the lowest-value guesses: they go last
BACKUP_SUFFIXES = (".bak", ".old", "~", ".orig", ".save")
MAGIC = {".zip": "PK", ".tar.gz": "\x1f", ".tgz": "\x1f", ".gz": "\x1f", ".7z": "7z", ".rar": "Rar!", ".sqlite": "SQLite format 3", ".sqlite3": "SQLite format 3", ".db": "SQLite format 3"}
_ENV = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*\s*[=:]\s*\S+", re.M)
_SQL = re.compile(r"CREATE TABLE|INSERT INTO|-- (?:MySQL|PostgreSQL) dump|DROP TABLE IF EXISTS", re.I)
_LOG = re.compile(r"(?:Traceback \(most recent|Exception in thread|at [\w.$]+\([\w.]+:\d+\)|\[\d{4}-\d\d-\d\d[ T]\d\d:\d\d|\b(?:ERROR|WARN|FATAL)\b.{0,80}\bat\b)")


def candidates(urls, cap: int) -> list[str]:
    """Risky-extension URLs first, then backup variants of server-side code/config, then of JS/HTML; query strings dropped.
    The cap is shared out host by host so one noisy host cannot starve the others."""
    tiers: tuple[dict, dict, dict] = ({}, {}, {})
    for url in sorted(set(urls)):
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            continue
        path = parsed.path.lower()
        base = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        if path.endswith(SENSITIVE_EXT):
            tiers[0][base] = None
        if path.endswith(CODE_EXT) and not path.endswith(BACKUP_SUFFIXES):
            for suffix in BACKUP_SUFFIXES:
                tiers[2 if path.endswith(FRONT_EXT) else 1][base + suffix] = None
    chosen: list[str] = []
    for tier in tiers:  # a lower tier only gets what the higher ones left over
        chosen += balanced([u for u in tier if u not in chosen], lambda url: urlparse(url).netloc, cap - len(chosen))
    return chosen


def proof(url: str, content_type: str, body: str) -> str | None:
    """Name of the content proof, or None. Pure so it can be tested without a server."""
    path = urlparse(url).path.lower()
    head = body[:2000]
    if "text/html" in content_type.lower() or head.lstrip()[:1] == "<" and "<?php" not in head[:20]:
        return None
    for ext, magic in MAGIC.items():
        if path.endswith(ext) and head.startswith(magic):
            return "archive/db magic"
    if _SQL.search(head) and path.endswith((".sql", ".dump", ".backup", ".bak", ".old")):
        return "sql dump"
    if "-----BEGIN" in head and path.endswith((".pem", ".key", ".p12", ".bak", ".old")):
        return "private key"
    if path.endswith((".env", ".ini", ".conf", ".config", ".yml", ".yaml", ".htpasswd", ".bak", ".old", ".orig", ".save", "~")) and len(_ENV.findall(head)) >= 3:
        return "config key=value"
    if path.endswith(".log") and _LOG.search(head):
        return "log with traces"
    if path.endswith(".map") and head.lstrip().startswith("{") and '"sources"' in head:
        return "source map"
    if "<?php" in head[:200] and path.endswith(BACKUP_SUFFIXES + (".php",)):
        return "raw php source"
    if path.endswith(BACKUP_SUFFIXES) and re.search(r"^\s*(?:using |import |package |public class |def |function )", head, re.M):
        return "raw source code"
    return None


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    live = live_bases(run_dir)  # archive URLs are rebased onto the scheme/port liveness found; dead hosts are dropped
    urls = [u for r in own_rows(run_dir, "historical_urls") if (u := archive_url(r, live))]
    urls += [r["url"] for stage in ("dir_bruteforce", "content_fuzz", "js_discovery", "source_leaks", "api_discovery") for r in own_rows(run_dir, stage) if r.get("url")]
    urls += [r["value"] for r in own_rows(run_dir, "js_endpoints") if r.get("kind") == "sourcemap" and r.get("value")]
    rows = [{"identifier": urlparse(u).hostname.lower(), "url": u} for u in candidates((u for u in urls if keep_live(u, live)), int(os.environ.get("BB_STATIC_MAX_URLS", "300")))
            if snapshot_guard.allows(urlparse(u).hostname)]
    return "inputs/static_files.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["static_files"], source="staticprobe")


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rate = rate_of(state_path, "static_files", 3)
    rows = []
    for item in items:
        stop(state_path)  # raw urllib loop: no subprocess to kill, so honour kill/pause between requests
        time.sleep(1 / rate)
        answer = fetch(item["url"], limit=65536, follow=False)  # a redirect to a login/404 page is not the file
        if not answer or answer[0] != 200:
            continue
        kind = proof(item["url"], answer[1].get("content-type", ""), answer[2])
        if kind:
            rows.append({"identifier": item["identifier"], "kind": "static_file", "url": item["url"], "proof": kind, "size": answer[1].get("content-length"),
                         "content_type": answer[1].get("content-type"), "status": answer[0], "flags": [f"static-file:{kind}"], "checked_at": _utcnow()})
    return UnitResult(rows)
