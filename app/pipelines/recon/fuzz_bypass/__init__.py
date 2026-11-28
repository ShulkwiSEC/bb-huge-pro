"""Stage — 403/401 access-control bypass probing (carlospolop/fuzzhttpbypass), policy-gated like
dir_bruteforce/nuclei: an active technique, never run without explicit program permission.

A row is kept only when fuzzhttpbypass itself classifies the result `confirmed` (a repeatable 2xx
that matches `--success-regex`, control-tested against a missing sibling path) or `candidate` (a
repeatable 403/401 -> 2xx with new content that still differs from that missing-path control). A
bare `changed` status-code flip is dropped here — that is exactly the generic-noise case the tool's
own classifier excludes, which is what "real data, not another generic message or error" means in
practice: the tool's control-path comparison, not a heuristic of ours.

Kept findings are replayed once more through httpx with the same (non-redacted) bypass headers to
capture a screenshot — the visual evidence a report needs alongside the raw response metadata.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _chunk_units, _normalize_host, _run_command, _run_dir, _utcnow, load_state
from ..param_mining.handoff import keep_live, live_bases, own_rows, status_of, stop

TOOLS = ("fuzzhttpbypass",)
KEPT_CLASSIFICATIONS = {"confirmed", "candidate"}
MAX_PROBES_PER_TARGET = 40  # fuzzhttpbypass's own --max-requests cap: bound one 403 path's traffic
DEFAULT_FUZZER_PATH = str(Path.home() / ".local/403bypasser/fuzzhttpbypass.py")
FORBIDDEN_FROM = ("liveness", "dir_bruteforce", "content_fuzz", "api_discovery", "source_leaks")  # every stage that records the status of a URL it requested


def _forbidden_rows(run_dir: Path) -> list[dict]:
    """Every 403/401 URL already committed by earlier stages of this run (status key is `status` or `status_code` depending on the stage)."""
    live = live_bases(run_dir)
    rows = []
    for stage in FORBIDDEN_FROM:
        for row in own_rows(run_dir, stage):
            if status_of(row) in (401, 403) and row.get("url") and row.get("kind") != "vhost" and row.get("live", True) and keep_live(row["url"], live):
                rows.append({"url": row["url"], "identifier": row.get("identifier") or _normalize_host(row["url"])})
    return rows


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    seen: set[str] = set()
    unique = []
    for row in _forbidden_rows(run_dir):
        if row["identifier"] and snapshot_guard.allows(row["identifier"]) and row["url"] not in seen:
            seen.add(row["url"])
            unique.append(row)
    relative = "inputs/fuzz_bypass.jsonl"
    units = _chunk_units(unique, state["chunk_sizes"]["fuzz_bypass"])
    return relative, unique, units


def _fuzzer_path() -> str | None:
    configured = os.environ.get("BB_FUZZHTTPBYPASS_PATH", DEFAULT_FUZZER_PATH)
    if configured and Path(configured).is_file():
        return configured
    return _binary("fuzzhttpbypass")


def _screenshot(state_path: Path, unit: dict, run_dir: Path, url: str, headers: dict) -> str | None:
    """One best-effort httpx screenshot of the bypassed response — evidence, never required."""
    if os.getenv("BB_RECON_SCREENSHOTS", "1") == "0":
        return None
    probe_dir = run_dir / "fuzz_bypass" / "screenshot"
    command = [_binary("httpx"), "-silent", "-json", "-u", url, "-ss", "-system-chrome", "-srd", str(probe_dir), "-timeout", "15"]
    for name, value in headers.items():
        command += ["-H", f"{name}: {value}"]
    try:
        lines = _run_command(state_path, "fuzz_bypass", unit, command, timeout=60)
    except UnitFailure:
        stop(state_path)  # a kill is not a screenshot failure: stop instead of launching one more httpx per finding
        return None  # screenshots are evidence, not a required field — never fail the finding over one
    except Exception:
        return None
    for line in lines:
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if data.get("screenshot_path_rel"):
            return f"fuzz_bypass/screenshot/{data['screenshot_path_rel']}"
    return None


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    fuzzer = _fuzzer_path()
    if not fuzzer:
        raise UnitFailure("fuzzhttpbypass is not installed")
    run_dir = _run_dir(state_path)
    rate = float((load_state(state_path).get("policy", {}).get("fuzz_bypass") or {}).get("rate") or 2)
    rows: list[dict] = []
    raw_dir = run_dir / "fuzz_bypass" / "raw"  # the tool's full JSON (baseline, changed/dropped results) is kept for audit
    for item in items:
        stop(state_path)
        handle = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        out_path = handle.name
        handle.close()
        try:
            _run_command(
                state_path, "fuzz_bypass", unit,
                [fuzzer, "-u", item["url"], "--json", out_path, "--checks", "paths", "methods", "headers", "auth", "protocol",
                 "--rate", f"{rate:g}", "--concurrency", "2", "--timeout", "10", "--max-requests", str(MAX_PROBES_PER_TARGET)],
                timeout=300,
            )
            try:
                results = json.loads(Path(out_path).read_text(encoding="utf-8"))
                raw_dir.mkdir(parents=True, exist_ok=True)
                (raw_dir / f"{hashlib.sha1(item['url'].encode()).hexdigest()[:12]}.json").write_text(json.dumps(results), encoding="utf-8")
            except (OSError, json.JSONDecodeError):
                results = []
        finally:
            Path(out_path).unlink(missing_ok=True)
        for result in results:
            for finding in result.get("findings", []):
                if finding.get("classification") not in KEPT_CLASSIFICATIONS:
                    continue
                request = finding["request"]
                response = finding.get("response") or {}
                headers = {name: value for name, value in request["headers"].items() if value != "<redacted>"}
                screenshot = _screenshot(state_path, unit, run_dir, request["url"], headers)
                rows.append({
                    "identifier": item["identifier"],
                    "url": request["url"],
                    "method": request["method"],
                    "headers": headers,
                    "classification": finding["classification"],
                    "category": finding["category"],
                    "name": finding["name"],
                    "status_code": response.get("status"),
                    "status": response.get("status"),
                    "response_length": response.get("length"),
                    "response_digest": response.get("digest"),
                    "baseline_status": (result.get("baseline") or {}).get("status"),
                    "screenshot": screenshot,
                    "flags": [f"{finding['classification']}:{finding['category']}"],
                    "discovered_at": _utcnow(),
                })
    return UnitResult(rows)
