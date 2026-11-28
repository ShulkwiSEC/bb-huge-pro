"""Stage 4a — deterministic JS secret/endpoint extraction, zero AI tokens.

4b (optional AI triage) is a decoupled side-channel that reads this stage's
committed `js-findings.jsonl` after the fact; it has no code here and no
stage-transition authority (see `00`/`01`'s AI-assist decoupling contract).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import (
    UnitFailure,
    UnitResult,
    _binary,
    _chunk_units,
    _read_snapshot,
    _redact,
    _run_command,
    _run_dir,
    _sha256_bytes,
    _utcnow,
    load_state,
)
from .._common import fetch_js
from ..historical.handoff import check_stop, js_candidates, pause

TOOLS = ("trufflehog3",)

SECRET_PATTERNS = {
    "aws_access_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "github_token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,255}\b"),
    "google_api_key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "generic_secret": re.compile(
        r"(?i)(?:api[_-]?key|secret|token|password)\s*[:=]\s*['\"]([A-Za-z0-9_./+=-]{20,})['\"]"
    ),
}
ENDPOINT_RE = re.compile(
    r"(?P<quote>['\"])(?P<value>(?:https?://[^'\"\s]+|/(?:api|v1|v2|graphql)(?:/[^'\"\s]*)?))(?P=quote)"
)


def _row_url(row: dict) -> str:
    if row.get("url"):
        return row["url"]
    return f"{row.get('protocol', 'https')}://{row['identifier']}{row.get('path', '/') or '/'}"


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    # the same script list js_endpoints reads: scripts live pages load (js_discovery) first, then historical .js URLs on live hosts
    rows = js_candidates(run_dir, snapshot_guard, int(os.environ.get("BB_JS_MINING_MAX", "1000")))
    if not rows:
        # last resort, and never silent: execute() puts a warning on every unit that mines these rows
        portal = run_dir.parents[1] / "recon" / "portal-endpoints.generated.jsonl"
        if portal.is_file():
            for row in _read_snapshot(portal.parent, portal.name):
                if isinstance(row, dict):
                    parsed = urlparse(_row_url(row))
                    if parsed.path.lower().endswith(".js") and snapshot_guard.allows(parsed.hostname or ""):
                        rows.append({"identifier": (parsed.hostname or "").lower(), "url": _row_url(row), "source": "portal-endpoints"})
    return "inputs/js_secret_mining.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["js_secret_mining"])


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rows: list[dict] = []
    warnings = []
    state = load_state(state_path)
    run_dir = _run_dir(state_path, state)
    trufflehog_only = state.get("selected_tool") == "trufflehog3"
    rate = (state.get("policy", {}).get("js_secret_mining") or {}).get("rate")
    if any(item.get("source") == "portal-endpoints" for item in items):
        warnings.append("no js_discovery/historical_urls scripts in this run: mining the workspace portal-endpoints.generated.jsonl instead (not produced by this run)")
    for index, item in enumerate(items):
        if rate and index:  # explicit program ceiling: never fetch bundles faster than it allows
            pause(state_path, 1 / rate)
        else:
            check_stop(state_path)
        bundle_url = _row_url(item)
        cached = fetch_js(run_dir, bundle_url)  # one download per run, shared with js_endpoints / js_deep
        if not cached:
            warnings.append(f"skipped {bundle_url}: not fetchable as JavaScript")  # 404/403/HTML/network: one dead bundle must not kill the chunk
            continue
        body = cached.read_text(encoding="utf-8")
        host = (urlparse(bundle_url).hostname or "").lower()
        content_hash = _sha256_bytes(body.encode())
        for match in (() if trufflehog_only else ENDPOINT_RE.finditer(body)):
            value = match.group("value")
            parsed = urlparse(value)
            path = parsed.path or value
            rows.append({
                "kind": "endpoint_candidate", "identifier": host, "path": path,
                "bundle_url": bundle_url, "bundle_sha256": content_hash,
                "validation_status": "unverified", "ai_triage": None,
                "found_at": _utcnow(),
            })
        for pattern, detector in (() if trufflehog_only else SECRET_PATTERNS.items()):
            for match in detector.finditer(body):
                candidate = match.group(1) if match.lastindex else match.group(0)
                rows.append({
                    "kind": "secret_candidate", "identifier": host, "bundle_url": bundle_url,
                    "bundle_sha256": content_hash, "pattern": pattern,
                    "excerpt_redacted": _redact(candidate),
                    "validation_status": "unverified", "ai_triage": None,
                })
        tool = _binary("trufflehog3")
        if trufflehog_only and not tool:
            raise UnitFailure("trufflehog3 is not installed")
        if tool:
            # trufflehog3 treats a file argument as its *config file* and crashes on JS, so give it a
            # private directory holding the bundle; its `--format json` output is one pretty-printed array.
            raw_dir = run_dir / ".parts" / "js_secret_mining" / ".raw"
            raw_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            scan_dir = Path(tempfile.mkdtemp(dir=raw_dir))
            try:
                os.chmod(scan_dir, 0o700)
                (scan_dir / "bundle.js").write_text(body, encoding="utf-8")
                try:
                    lines = _run_command(state_path, "js_secret_mining", unit, [tool, "--format", "json", str(scan_dir)])
                except UnitFailure as failure:
                    warnings.append(f"trufflehog3 failed on {bundle_url}: {str(failure)[:300]}")
                    continue
                try:
                    findings = json.loads("\n".join(lines)) if lines else []
                except json.JSONDecodeError:
                    warnings.append(f"trufflehog3 returned unreadable output for {bundle_url}")
                    continue
                for finding in findings if isinstance(findings, list) else []:
                    rule = finding.get("rule") or {}
                    rows.append({
                        "kind": "secret_candidate", "identifier": host, "bundle_url": bundle_url,
                        "bundle_sha256": content_hash, "pattern": rule.get("id") or "trufflehog3",
                        "excerpt_redacted": _redact(str(finding.get("secret") or "")) or "[redacted by trufflehog3]",
                        "validation_status": "unverified", "ai_triage": None,
                    })
            finally:
                shutil.rmtree(scan_dir, ignore_errors=True)
        else:
            warnings.append("trufflehog3 is not installed; curated detectors completed")
    return UnitResult(rows, warnings=sorted(set(warnings)))
