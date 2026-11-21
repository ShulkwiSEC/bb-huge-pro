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

import json
import os
import tempfile
from pathlib import Path

from ...checkpoint.state import OUTPUT_FILES, UnitFailure, UnitResult, _binary, _chunk_units, _normalize_host, _read_snapshot, _run_command, _run_dir, _utcnow, load_state

TOOLS = ("fuzzhttpbypass",)
KEPT_CLASSIFICATIONS = {"confirmed", "candidate"}
MAX_PROBES_PER_TARGET = 40  # fuzzhttpbypass's own --max-requests cap: bound one 403 path's traffic
DEFAULT_FUZZER_PATH = "/home/shulkwisec/.local/403bypasser/fuzzhttpbypass.py"


def _forbidden_rows(run_dir: Path) -> list[dict]:
    """Every 403/401 row already committed by earlier stages — the only inputs worth bypassing."""
    rows = []
    for stage in ("liveness", "dir_bruteforce"):
        path = run_dir / OUTPUT_FILES[stage]
        for row in (_read_snapshot(run_dir, OUTPUT_FILES[stage]) if path.exists() else []):
            if isinstance(row, dict) and row.get("status_code") in (401, 403) and row.get("url"):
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
    except Exception:
        return None  # screenshots are evidence, not a required field — never fail the finding over one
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
    rate = (load_state(state_path).get("policy", {}).get("fuzz_bypass") or {}).get("rate") or 2
    rows: list[dict] = []
    for item in items:
        handle = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        out_path = handle.name
        handle.close()
        try:
            _run_command(
                state_path, "fuzz_bypass", unit,
                [fuzzer, "-u", item["url"], "--json", out_path, "--checks", "paths", "methods", "headers", "auth", "protocol",
                 "--rate", str(rate), "--concurrency", "2", "--timeout", "10", "--max-requests", str(MAX_PROBES_PER_TARGET)],
                timeout=300,
            )
            try:
                results = json.loads(Path(out_path).read_text(encoding="utf-8"))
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
                    "response_length": response.get("length"),
                    "response_digest": response.get("digest"),
                    "baseline_status": (result.get("baseline") or {}).get("status"),
                    "screenshot": screenshot,
                    "flags": [f"{finding['classification']}:{finding['category']}"],
                    "discovered_at": _utcnow(),
                })
    return UnitResult(rows)
