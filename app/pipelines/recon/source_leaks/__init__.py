"""Stage — exposed source and secrets: `/.git`, `/.env` and friends, then git-dumper + gitleaks on a confirmed repo.

A handful of fixed GETs per live host (policy-gated like content discovery). A hit needs content proof, not a status code:
`.git/HEAD` must start with `ref:`, `.env` must look like KEY=VALUE lines and not HTML. Repositories are dumped into the
run directory and scanned with `gitleaks --redact`, so a secret value is never stored in the output rows.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _chunk_units, _run_command, _run_dir, _utcnow
from .._common import fetch, rate_of
from ..historical.handoff import dir_prefixes, path_hints, pause, web_targets

TOOLS = ("git-dumper", "gitleaks")
MAX_DUMPS = 3  # repositories dumped per run
_ENV_LINE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*\s*=\s*\S*", re.M)
PROBES = {
    "/.git/HEAD": ("exposed_git", lambda body: body.lstrip().startswith("ref:")),
    "/.env": ("exposed_env", lambda body: len(_ENV_LINE.findall(body)) >= 2 and "<html" not in body[:300].lower()),
    "/.svn/entries": ("exposed_svn", lambda body: body[:2].strip().isdigit() and "dir" in body[:200]),
}


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    # every live web origin (incl. alt ports) plus the application directories already seen in archives / brute force, where /app/.env lives
    hints = path_hints(run_dir, snapshot_guard)
    rows = [{"identifier": t["identifier"], "url": t["origin"], "roots": dir_prefixes(hints.get(t["identifier"], []))} for t in web_targets(run_dir, snapshot_guard)]
    return "inputs/source_leaks.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["source_leaks"], source="probe")


def parse_gitleaks(report: list, identifier: str, repo_url: str) -> list[dict]:
    return [{"identifier": identifier, "kind": "secret_candidate", "url": repo_url, "rule": hit.get("RuleID"), "file": hit.get("File"),
             "commit": (hit.get("Commit") or "")[:12], "excerpt_redacted": "REDACTED", "validation_status": "unverified",
             "flags": ["git-secret"], "checked_at": _utcnow()} for hit in report if isinstance(hit, dict)]


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rate = rate_of(state_path, "source_leaks", 5)
    run_dir = _run_dir(state_path)
    dump_root = run_dir / "source_leaks"
    dumped = sum(1 for d in dump_root.glob("*") if d.is_dir()) if dump_root.is_dir() else 0  # the cap is per run, not per unit
    rows, warnings = [], []
    for item in items:
        origin = f"{urlparse(item['url']).scheme}://{urlparse(item['url']).netloc}"  # pinned to the in-scope identifier by build_input
        stop = False
        for root in ["", *(item.get("roots") or [])]:
            for path, (kind, proof) in PROBES.items():
                pause(state_path, 1 / rate)  # also the kill/pause check between requests
                answer = fetch(origin + root + path, timeout=10, limit=20000, follow=False)
                if answer is None or answer[0] in (429, 503):
                    warnings.append(f"{item['identifier']}: {'unreachable' if answer is None else f'HTTP {answer[0]} rate limited'}; remaining probes skipped")
                    stop = True
                    break
                if answer[0] != 200 or not proof(answer[2]):
                    continue
                rows.append({"identifier": item["identifier"], "kind": kind, "url": origin + root + path, "flags": [kind], "checked_at": _utcnow()})
                if kind == "exposed_git" and dumped < MAX_DUMPS and _binary("git-dumper") and _binary("gitleaks"):
                    dumped += 1
                    rows += _dump_and_scan(state_path, unit, dump_root, item["identifier"], origin, root, warnings)
            if stop:
                break
    return UnitResult(rows, warnings=sorted(set(warnings)))


def _dump_and_scan(state_path: Path, unit: dict, dump_root: Path, identifier: str, origin: str, root: str, warnings: list[str]) -> list[dict]:
    target = dump_root / re.sub(r"[^A-Za-z0-9.-]+", "_", f"{urlparse(origin).netloc}{root}")
    report = target.with_suffix(".gitleaks.json")
    shutil.rmtree(target, ignore_errors=True)  # a retried unit must not scan a half-written dump
    report.unlink(missing_ok=True)
    try:
        _run_command(state_path, "source_leaks", unit, [_binary("git-dumper"), "-j", "2", "--timeout", "10", origin + root + "/.git/", str(target)], timeout=600)
        _run_command(state_path, "source_leaks", unit, [_binary("gitleaks"), "git", "--no-banner", "--redact", "-f", "json", "-r", str(report), str(target)], timeout=300)
    except UnitFailure as failure:  # an operator stop is OperatorStop (not a UnitFailure) and propagates
        if failure.retryable:
            raise
        warnings.append(f"{identifier}: git dump/scan failed: {str(failure)[:160]}")
    if not report.exists():
        return []
    try:
        return parse_gitleaks(json.loads(report.read_text(encoding="utf-8") or "[]"), identifier, origin + root + "/.git/")
    except json.JSONDecodeError:
        return []
