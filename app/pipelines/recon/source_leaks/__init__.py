"""Stage — exposed source and secrets: `/.git`, `/.env` and friends, then git-dumper + gitleaks on a confirmed repo.

A handful of fixed GETs per live host (policy-gated like content discovery). A hit needs content proof, not a status code:
`.git/HEAD` must start with `ref:`, `.env` must look like KEY=VALUE lines and not HTML. Repositories are dumped into the
run directory and scanned with `gitleaks --redact`, so a secret value is never stored in the output rows.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _chunk_units, _http_text, _run_command, _run_dir, _utcnow
from .._common import live_hosts, rate_of

TOOLS = ("git-dumper", "gitleaks")
MAX_DUMPS = 3  # repositories dumped per run
_ENV_LINE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*\s*=\s*\S*", re.M)
PROBES = {
    "/.git/HEAD": ("exposed_git", lambda body: body.lstrip().startswith("ref:")),
    "/.env": ("exposed_env", lambda body: len(_ENV_LINE.findall(body)) >= 2 and "<html" not in body[:300].lower()),
    "/.svn/entries": ("exposed_svn", lambda body: body[:2].strip().isdigit() and "dir" in body[:200]),
}


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    rows = [{"identifier": h["identifier"], "url": h["url"]} for h in live_hosts(run_dir, snapshot_guard)]
    return "inputs/source_leaks.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["source_leaks"], source="probe")


def _fetch(url: str) -> str | None:
    try:
        return _http_text(url, timeout=10)[:20000]
    except UnitFailure:
        return None  # 404/403/timeouts are the normal case, not a failure


def parse_gitleaks(report: list, identifier: str, repo_url: str) -> list[dict]:
    return [{"identifier": identifier, "kind": "secret_candidate", "url": repo_url, "rule": hit.get("RuleID"), "file": hit.get("File"),
             "commit": (hit.get("Commit") or "")[:12], "excerpt_redacted": "REDACTED", "validation_status": "unverified",
             "flags": ["git-secret"], "checked_at": _utcnow()} for hit in report if isinstance(hit, dict)]


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    import json
    rate = rate_of(state_path, "source_leaks", 5)
    rows, dumped = [], 0
    for item in items:
        base = f"{urlparse(item['url']).scheme}://{urlparse(item['url']).netloc}"
        for path, (kind, proof) in PROBES.items():
            time.sleep(1 / rate)
            body = _fetch(base + path)
            if body is None or not proof(body):
                continue
            rows.append({"identifier": item["identifier"], "kind": kind, "url": base + path, "flags": [kind], "checked_at": _utcnow()})
            if kind == "exposed_git" and dumped < MAX_DUMPS and _binary("git-dumper") and _binary("gitleaks"):
                dumped += 1
                target = _run_dir(state_path) / "source_leaks" / item["identifier"]
                report = target.with_suffix(".gitleaks.json")
                try:
                    _run_command(state_path, "source_leaks", unit, [_binary("git-dumper"), "-j", "2", "--timeout", "10", base + "/.git/", str(target)], timeout=600)
                    _run_command(state_path, "source_leaks", unit, [_binary("gitleaks"), "git", "--no-banner", "--redact", "-f", "json", "-r", str(report), str(target)], timeout=300)
                except UnitFailure as failure:
                    if failure.retryable:
                        raise
                if report.exists():
                    try:
                        rows += parse_gitleaks(json.loads(report.read_text(encoding="utf-8") or "[]"), item["identifier"], base + "/.git/")
                    except json.JSONDecodeError:
                        pass
    return UnitResult(rows)
