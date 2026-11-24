"""Resume/execute engine: commit protocol, drift detection, executor lease.

This module owns generic stage orchestration; it never encodes a specific
tool invocation itself — that lives one per concern in the five stage
packages (`discovery`, `liveness`, `historical`, `js_miner`, `misconfig`),
reached through the small registries below.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import urlparse

from ..recon import (api_discovery, asset_intel, change_monitor, cloud_assets, content_fuzz, cve_match, cve_verify, dir_bruteforce, discovery, fuzz_bypass,
                     historical, js_deep, js_discovery, js_endpoints, js_miner, liveness, misconfig, param_mining, ports, source_leaks, static_files, takeover_scan,
                     tech_fingerprint, vuln_probes)
from .policy import stage_rate, stage_verdict, unit_verdict
from .state import (
    OUTPUT_FILES,
    STAGES,
    TERMINAL_STAGE_STATES,
    MAX_ATTEMPTS,
    ExecutorBusy,
    PipelineError,
    ScopeGuard,
    UnitFailure,
    _binary_fingerprint,
    _exec_lock_path,
    _json,
    _lock,
    _read_snapshot,
    _run_dir,
    _sha256_bytes,
    _sha256_file,
    _utcnow,
    _write_part,
    _write_snapshot,
    load_state,
    mutate_state,
)

STAGE_BUILDERS = {
    "discovery": discovery.build_input,
    "liveness": liveness.build_input,
    "cve_match": cve_match.build_input,
    "cve_verify": cve_verify.build_input,
    "port_scan": ports.build_input,
    "tech_fingerprint": tech_fingerprint.build_input,
    "dir_bruteforce": dir_bruteforce.build_input,
    "js_discovery": js_discovery.build_input,
    "param_mining": param_mining.build_input,
    "historical_urls": historical.build_input,
    "js_secret_mining": js_miner.build_input,
    "misconfig_scan": misconfig.build_input,
    "fuzz_bypass": fuzz_bypass.build_input,
    "js_deep": js_deep.build_input,
    "static_files": static_files.build_input,
    "takeover_scan": takeover_scan.build_input,
    "asset_intel": asset_intel.build_input,
    "cloud_assets": cloud_assets.build_input,
    "content_fuzz": content_fuzz.build_input,
    "source_leaks": source_leaks.build_input,
    "api_discovery": api_discovery.build_input,
    "js_endpoints": js_endpoints.build_input,
    "vuln_probes": vuln_probes.build_input,
    "change_monitor": change_monitor.build_input,
}
STAGE_EXECUTE = {
    "discovery": discovery.execute,
    "liveness": liveness.execute,
    "cve_match": cve_match.execute,
    "cve_verify": cve_verify.execute,
    "port_scan": ports.execute,
    "tech_fingerprint": tech_fingerprint.execute,
    "dir_bruteforce": dir_bruteforce.execute,
    "js_discovery": js_discovery.execute,
    "param_mining": param_mining.execute,
    "historical_urls": historical.execute,
    "js_secret_mining": js_miner.execute,
    "misconfig_scan": misconfig.execute,
    "fuzz_bypass": fuzz_bypass.execute,
    "js_deep": js_deep.execute,
    "static_files": static_files.execute,
    "takeover_scan": takeover_scan.execute,
    "asset_intel": asset_intel.execute,
    "cloud_assets": cloud_assets.execute,
    "content_fuzz": content_fuzz.execute,
    "source_leaks": source_leaks.execute,
    "api_discovery": api_discovery.execute,
    "js_endpoints": js_endpoints.execute,
    "vuln_probes": vuln_probes.execute,
    "change_monitor": change_monitor.execute,
}
STAGE_TOOLS = {
    "discovery": discovery.TOOLS,
    "liveness": liveness.TOOLS,
    "cve_match": cve_match.TOOLS,
    "cve_verify": cve_verify.TOOLS,
    "port_scan": ports.TOOLS,
    "tech_fingerprint": tech_fingerprint.TOOLS,
    "dir_bruteforce": dir_bruteforce.TOOLS,
    "js_discovery": js_discovery.TOOLS,
    "param_mining": param_mining.TOOLS,
    "historical_urls": historical.TOOLS,
    "js_secret_mining": js_miner.TOOLS,
    "misconfig_scan": misconfig.TOOLS,
    "fuzz_bypass": fuzz_bypass.TOOLS,
    "js_deep": js_deep.TOOLS,
    "static_files": static_files.TOOLS,
    "takeover_scan": takeover_scan.TOOLS,
    "asset_intel": asset_intel.TOOLS,
    "cloud_assets": cloud_assets.TOOLS,
    "content_fuzz": content_fuzz.TOOLS,
    "source_leaks": source_leaks.TOOLS,
    "api_discovery": api_discovery.TOOLS,
    "js_endpoints": js_endpoints.TOOLS,
    "vuln_probes": vuln_probes.TOOLS,
    "change_monitor": change_monitor.TOOLS,
}
RUNNABLE_TOOLS = {
    **STAGE_TOOLS,
    "discovery": (*discovery.TOOLS, *(("chaos",) if os.getenv("CHAOS_API_KEY") else ())),
    "historical_urls": (*historical.TOOLS, "cdx", "theHarvester"),
}


def _event(state: dict, stage: str, status: str, message: str) -> None:
    state.setdefault("activity", []).append({"at": _utcnow(), "stage": stage, "status": status, "message": message})
    state["activity"] = state["activity"][-100:]


MAX_AUTO_WAIT = 900  # seconds a background run will sleep for a retry window before handing the run back


def _wait_for_retry(state_path: Path, retry_at: datetime) -> dict | None:
    """Sleep until `retry_at`, staying responsive to pause/kill. Returns the paused/killed state, else None."""
    while (remaining := (retry_at - datetime.now(timezone.utc)).total_seconds()) > 0:
        stopped = _pause_if_requested(state_path)
        if stopped:
            return stopped
        time.sleep(min(remaining, 2))
    return None


def _pause_if_requested(state_path: Path) -> dict | None:
    current = load_state(state_path)
    if current.get("kill_requested"):
        return mutate_state(state_path, lambda state: state.update(status="killed", lease_owner=None))
    if not current.get("pause_requested"):
        return None

    def pause(state):
        state["status"] = "paused"
        state["lease_owner"] = None
        _event(state, "pipeline", "paused", "Paused after the current work unit")

    return mutate_state(state_path, pause)


class SystemExecutor:
    """Dispatches one committed work unit to its owning stage package."""

    def execute(self, state_path: Path, stage: str, unit: dict, items: list):
        return STAGE_EXECUTE[stage](state_path, unit, items)


def _toolchain(stage: str, executor, selected_tool: str | None = None) -> tuple[list[dict], str]:
    if selected_tool and selected_tool not in STAGE_TOOLS[stage]:
        details = [{"name": selected_tool, "version": "api"}]
    elif selected_tool and not hasattr(executor, "fingerprints"):
        details = [_binary_fingerprint(selected_tool)]
    elif hasattr(executor, "fingerprints"):
        details = executor.fingerprints(stage)
    else:
        details = [_binary_fingerprint(name) for name in STAGE_TOOLS[stage]]
    if selected_tool:
        details = [item for item in details if item["name"] == selected_tool]
    return details, _sha256_bytes(_json({"stage": stage, "chunking": 1, "tools": details}).encode())


def _natural_key(stage: str, row: dict | str):
    if isinstance(row, str):
        return row
    if stage == "discovery":
        return row.get("category"), row.get("value")
    if stage == "liveness":
        return row.get("identifier")
    if stage == "port_scan":
        return row.get("identifier"), row.get("port")
    if stage == "cve_match":
        return row.get("identifier"), row.get("product"), row.get("cve")
    if stage == "cve_verify":
        return row.get("identifier"), row.get("cve")
    if stage == "tech_fingerprint":
        return row.get("identifier"), row.get("url")
    if stage == "dir_bruteforce":
        return row.get("identifier"), row.get("url")
    if stage == "js_discovery":
        return row.get("url")
    if stage == "param_mining":
        return row.get("identifier"), row.get("url"), tuple(row.get("params") or ())
    if stage == "historical_urls":
        return row.get("identifier"), row.get("path"), row.get("protocol")
    if stage == "js_secret_mining":
        return row.get("kind"), row.get("bundle_url"), row.get("pattern") or row.get("path")
    return _json(row)


def _materialize(state_path: Path, stage: str) -> tuple[str, int]:
    state = load_state(state_path)
    run_dir = _run_dir(state_path, state)
    seen: dict[object, dict | str] = {}
    sources: dict[object, set[str]] = {}
    raw_lines: list[str] = []
    for unit in state["stages"][stage]["units"]:
        if unit.get("status") != "committed":
            continue
        part = run_dir / unit["output_part"]
        for line in part.read_text(encoding="utf-8").splitlines():
            if stage == "misconfig_scan":
                if line not in seen:
                    seen[line] = line
                    raw_lines.append(line)
                continue
            row = json.loads(line)
            key = _natural_key(stage, row)
            if key not in seen:
                seen[key] = row
            if stage == "discovery":
                sources.setdefault(key, set()).update(row.get("sources", [row.get("source")]))
    if stage == "discovery":
        for key, row in seen.items():
            row.pop("source", None)
            row["sources"] = sorted(source for source in sources[key] if source)
    rows = raw_lines if stage == "misconfig_scan" else [seen[key] for key in sorted(seen, key=str)]
    output = run_dir / OUTPUT_FILES[stage]
    digest, count = _write_snapshot(output, rows)

    def update(current):
        current_stage = current["stages"][stage]
        current_stage["output_sha256"] = digest
        current_stage["count"] = count

    mutate_state(state_path, update)
    if stage == "js_secret_mining":
        _merge_js_endpoints(state_path, rows)
    return digest, count


def _merge_js_endpoints(state_path: Path, findings: list[dict | str]) -> None:
    state = load_state(state_path)
    run_dir = _run_dir(state_path, state)
    url_path = run_dir / OUTPUT_FILES["historical_urls"]
    urls = _read_snapshot(run_dir, OUTPUT_FILES["historical_urls"]) if url_path.exists() else []
    merged = {_natural_key("historical_urls", row): row for row in urls if isinstance(row, dict)}
    for finding in findings:
        if not isinstance(finding, dict) or finding.get("kind") != "endpoint_candidate":
            continue
        bundle = urlparse(finding["bundle_url"])
        row = {
            "identifier": bundle.hostname,
            "path": finding["path"],
            "protocol": bundle.scheme if bundle.scheme in {"http", "https"} else "https",
            "discovered_by": "js-mining",
            "found_at": finding.get("found_at") or _utcnow(),
        }
        merged.setdefault(_natural_key("historical_urls", row), row)
    digest, count = _write_snapshot(url_path, [merged[key] for key in sorted(merged, key=str)])

    def update(current):
        stage_state = current["stages"]["historical_urls"]
        stage_state["output_sha256"] = digest
        stage_state["count"] = count

    mutate_state(state_path, update)


def _stage_input(state_path: Path, stage: str, snapshot_guard: ScopeGuard) -> tuple[str, list, list[dict]]:
    state = load_state(state_path)
    run_dir = _run_dir(state_path, state)
    relative, rows, units = STAGE_BUILDERS[stage](state, run_dir, snapshot_guard)
    _write_snapshot(run_dir / relative, rows)
    return relative, rows, units


def _apply_policy(state_path: Path, stage: str) -> bool:
    """Gate active stages on the program rules. Returns False when the stage was skipped."""
    verdict = stage_verdict(state_path, stage)
    if verdict is None:
        policy: dict = {}
        rate = stage_rate(state_path, stage)
        if rate:
            policy["rate"] = rate
        extra = unit_verdict(state_path, stage)  # e.g. Arjun inside param_mining
        if extra is not None:
            policy["active"] = extra["verdict"] != "DENY"
            policy["active_rate"] = extra.get("rate_ceiling")
            policy["active_reason"] = extra["reason"]
        if policy:
            mutate_state(state_path, lambda current: current.setdefault("policy", {}).__setitem__(stage, {**policy, "quote": None}))
        return True
    denied = verdict["verdict"] == "DENY"
    if denied:
        run_dir = _run_dir(state_path)
        _write_snapshot(run_dir / OUTPUT_FILES[stage], [])

    def update(current):
        if denied:
            detail = current["stages"][stage]
            detail["status"] = "skipped"
            detail["errors"] = [{"warning": f"Skipped by program policy: {verdict['reason']}", "quote": verdict.get("deciding_quote")}]
            _event(current, stage, "skipped", f"Program policy DENY for {verdict['tool']}")
        else:
            current.setdefault("policy", {})[stage] = {"rate": verdict.get("rate_ceiling"), "quote": verdict.get("deciding_quote")}

    mutate_state(state_path, update)
    return not denied


def _in_scope_rows(rows: list, snapshot_guard: ScopeGuard, current_guard: ScopeGuard) -> list:
    """Drop rows about hosts outside the run's scope. Tools such as gau, waybackurls and ParamSpider return every
    host they know under the domain, including the program's out-of-scope third parties."""
    kept = []
    for row in rows:
        if isinstance(row, dict):
            host = row.get("identifier") or row.get("value") or urlparse(row.get("bundle_url") or row.get("url") or "").hostname
            if host and not (snapshot_guard.allows(host) and current_guard.allows(host)):
                continue
        kept.append(row)
    return kept


def _initialize_stage(state_path: Path, stage: str, snapshot_guard: ScopeGuard, executor) -> dict:
    relative, _, units = _stage_input(state_path, stage, snapshot_guard)
    state = load_state(state_path)
    selected_tool = state.get("selected_tool")
    if selected_tool and stage in {"discovery", "historical_urls", "param_mining"}:
        units = [unit for unit in units if unit.get("source") == selected_tool]
    run_dir = _run_dir(state_path, state)
    tools, toolchain_hash = _toolchain(stage, executor, selected_tool)
    input_hash = _sha256_file(run_dir / relative)
    parts = run_dir / ".parts" / stage
    parts.mkdir(parents=True, exist_ok=True)
    for unit in units:
        unit["toolchain_hash"] = toolchain_hash
        unit["argv_hash"] = _sha256_bytes(_json({"stage": stage, "source": unit.get("source"), "version": 1}).encode())

    def update(current):
        current_stage = current["stages"][stage]
        current_stage.update({
            "status": "running",
            "input_snapshot": relative,
            "input_sha256": input_hash,
            "input_count": len(_read_snapshot(run_dir, relative)),
            "chunk_size": current["chunk_sizes"].get(stage),
            "tools": tools,
            "toolchain_hash": toolchain_hash,
            "units": units,
            "last_committed_seq": 0,
            "errors": [{"warning": "No in-scope JavaScript URLs available; add a JS endpoint or run URL Collection", "info": True}] if stage == "js_secret_mining" and not units else [],
        })
        current["status"] = "running"
        _event(current, stage, "running", f"Started {stage.replace('_', ' ')}")
        for tool in tools:
            if tool.get("version") == "missing":
                _event(current, stage, "missing", f"ERROR: Binary not found: {tool['name']}")

    return mutate_state(state_path, update)


def _unit_items(state_path: Path, stage: str, unit: dict) -> list:
    if "literal_items" in unit:
        return unit["literal_items"]
    state = load_state(state_path)
    rows = _read_snapshot(_run_dir(state_path, state), state["stages"][stage]["input_snapshot"])
    return rows[unit["input_start"]:unit["input_end"]]


def _reconcile_parts(state_path: Path, stage: str):
    state = load_state(state_path)
    run_dir = _run_dir(state_path, state)
    changed = []
    for unit in state["stages"][stage]["units"]:
        if unit["status"] == "committed":
            continue
        part = run_dir / ".parts" / stage / f"{unit['seq']:06d}.jsonl"
        if not part.exists():
            continue
        digest = _sha256_file(part)
        if unit.get("pending_output_sha256") == digest:
            changed.append((unit["seq"], str(part.relative_to(run_dir)), digest, len(part.read_text(encoding="utf-8").splitlines())))
        else:
            part.rename(part.with_suffix(".jsonl.orphan"))
    if changed:
        def update(current):
            current_stage = current["stages"][stage]
            for seq, relative, digest, count in changed:
                unit = next(item for item in current_stage["units"] if item["seq"] == seq)
                unit.update(status="committed", output_part=relative, output_sha256=digest, rows=count, committed_at=_utcnow())
                unit.pop("pending_output_sha256", None)
            committed = [unit["seq"] for unit in current_stage["units"] if unit["status"] == "committed"]
            current_stage["last_committed_seq"] = max(committed, default=0)
        mutate_state(state_path, update)


def _terminate_stale_child(state_path: Path, stage: str):
    state = load_state(state_path)
    generation = state.get("lease_owner", {}).get("generation") if state.get("lease_owner") else None
    for unit in state["stages"][stage].get("units", []):
        pgid = unit.get("pgid")
        if unit.get("status") == "running" and pgid and unit.get("lease_generation") != generation:
            try:
                os.killpg(pgid, signal.SIGTERM)
            except ProcessLookupError:
                continue


def _check_drift(state_path: Path, stage: str, executor, *, override: bool) -> bool:
    state = load_state(state_path)
    run_dir = _run_dir(state_path, state)
    stage_state = state["stages"][stage]
    if _sha256_file(run_dir / stage_state["input_snapshot"]) != stage_state["input_sha256"]:
        reason = "input snapshot hash changed"
    else:
        _, current_hash = _toolchain(stage, executor, state.get("selected_tool"))
        reason = "toolchain fingerprint changed" if current_hash != stage_state["toolchain_hash"] else ""
    if not reason or override:
        if reason:
            mutate_state(state_path, lambda current: current.setdefault("drift_overrides", []).append({"stage": stage, "reason": reason, "at": _utcnow()}))
        return True
    mutate_state(state_path, lambda current: current["stages"][stage].update(status="blocked_drift", error=reason))
    return False


def _commit_unit(state_path: Path, stage: str, unit: dict, result) -> None:
    state = load_state(state_path)
    run_dir = _run_dir(state_path, state)
    part = run_dir / ".parts" / stage / f"{unit['seq']:06d}.jsonl"
    digest, count = _write_part(part, result.rows)

    def pending(current):
        owned = next(item for item in current["stages"][stage]["units"] if item["seq"] == unit["seq"])
        owned["pending_output_sha256"] = digest

    mutate_state(state_path, pending)

    def committed(current):
        current_stage = current["stages"][stage]
        owned = next(item for item in current_stage["units"] if item["seq"] == unit["seq"])
        owned.update(
            status="committed", output_part=str(part.relative_to(run_dir)), output_sha256=digest,
            rows=count, committed_at=_utcnow(), retry_after=None, next_retry_at=None,
        )
        owned.pop("pending_output_sha256", None)
        owned.pop("pid", None)
        owned.pop("pgid", None)
        current_stage["last_committed_seq"] = max(
            item["seq"] for item in current_stage["units"] if item["status"] == "committed"
        )
        if result.next_cursor:
            next_seq = max(item["seq"] for item in current_stage["units"]) + 1
            clone = {key: value for key, value in owned.items() if key not in {"output_part", "output_sha256", "rows", "committed_at", "pid", "pgid", "lease_generation"}}
            clone.update(seq=next_seq, id=f"cdx:{current['target']}:{result.next_cursor}", cursor=result.next_cursor, status="pending", attempt=0, pending_output_sha256=None)
            current_stage["units"].append(clone)
        for warning in result.warnings:
            current_stage["errors"].append({"unit": owned["id"], "error": warning, "warning": True, "at": _utcnow()})
        _event(current, stage, "done", f"Committed {owned['id']} · {count} rows")

    mutate_state(state_path, committed)


def _fail_unit(state_path: Path, stage: str, seq: int, failure: UnitFailure) -> str:
    state = load_state(state_path)
    unit = next(item for item in state["stages"][stage]["units"] if item["seq"] == seq)
    retry = failure.retryable and unit["attempt"] < MAX_ATTEMPTS
    status = "waiting_rate_limit" if retry else "failed"
    next_retry = (datetime.now(timezone.utc) + timedelta(seconds=failure.retry_after or 60)).isoformat().replace("+00:00", "Z") if retry else None

    def update(current):
        current_stage = current["stages"][stage]
        owned = next(item for item in current_stage["units"] if item["seq"] == seq)
        owned.update(status=status, error_class=type(failure).__name__, error=str(failure), retry_after=failure.retry_after or None, next_retry_at=next_retry)
        current_stage["errors"].append({"unit": owned["id"], "error": str(failure), "recoverable": retry, "at": _utcnow()})
        current_stage["status"] = status if retry else "running"
        _event(current, stage, status, f"{owned['id']} · {failure}")
    mutate_state(state_path, update)
    return status


def _allowed_items(items: list, snapshot_guard: ScopeGuard, current_guard: ScopeGuard) -> list:
    allowed = []
    for item in items:
        value = item.get("identifier") if isinstance(item, dict) else str(item)
        if snapshot_guard.allows(value) and current_guard.allows(value):
            allowed.append(item)
    return allowed


def _aggregate(state_path: Path) -> dict:
    def update(state):
        if state.get("kill_requested"):
            state["status"] = "killed"
            return
        if state.get("pause_requested"):
            state["status"] = "paused"
            return
        statuses = [stage["status"] for stage in state["stages"].values()]
        if any(status in {"blocked_scope", "blocked_drift", "waiting_rate_limit"} for status in statuses):
            state["status"] = next(status for status in statuses if status in {"blocked_scope", "blocked_drift", "waiting_rate_limit"})
        elif all(status in TERMINAL_STAGE_STATES for status in statuses):
            state["status"] = "completed" if all(status in {"completed", "skipped"} for status in statuses) else "completed_with_errors"
            state["completed_at"] = _utcnow()
        else:
            state["status"] = "running"
    return mutate_state(state_path, update)


def execute_run(
    state_path: str | Path,
    current_scope_entries: Iterable[str],
    *,
    current_excludes: Iterable[str] = (),
    executor=None,
    drift_override: bool = False,
    auto_wait: bool = False,
    on_progress: Callable[[str, str], None] | None = None,
) -> dict:
    """Run or resume all deterministic stages. It never invokes an AI provider."""
    state_path = Path(state_path)
    executor = executor or SystemExecutor()
    current_guard = ScopeGuard(current_scope_entries, current_excludes)
    state_loaded = False
    try:
        lease = _lock(_exec_lock_path(state_path), blocking=False)
        lease.__enter__()
    except ExecutorBusy:
        state = load_state(state_path)
        state_loaded = True
        state["attached"] = True
        return state
    try:
        state = load_state(state_path)
        state_loaded = True
        run_dir = _run_dir(state_path, state)
        scope_path = run_dir / "inputs" / "scope.snapshot.json"
        if _sha256_file(scope_path) != state["scope_snapshot_sha256"]:
            raise PipelineError("scope snapshot hash changed")
        snapshot = json.loads(scope_path.read_text(encoding="utf-8"))
        snapshot_guard = ScopeGuard(snapshot["entries"], snapshot.get("exclude", ()))
        if not snapshot_guard.allows(state["target"]) or not current_guard.allows(state["target"]):
            mutate_state(state_path, lambda current: current["stages"][current.get("target_stage") or next(name for name in current.get("stage_order", STAGES) if current["stages"][name]["status"] not in TERMINAL_STAGE_STATES)].update(status="blocked_scope"))
            return _aggregate(state_path)
        previous_generation = (state.get("lease_owner") or {}).get("generation", 0)
        owner = {"host": socket.gethostname(), "pid": os.getpid(), "started_at": _utcnow(), "heartbeat_at": _utcnow(), "generation": previous_generation + 1}
        mutate_state(state_path, lambda current: current.update(lease_owner=owner, status="running"))

        stage_kinds = {item["name"]: item["kind"] for item in state.get("workflow", ())}
        for stage in state.get("stage_order", STAGES):
            if state.get("target_stage") and stage != state["target_stage"]:
                continue
            paused = _pause_if_requested(state_path)
            if paused:
                return paused
            state = load_state(state_path)
            stage_state = state["stages"][stage]
            if stage_state["status"] in TERMINAL_STAGE_STATES:
                continue
            if stage_kinds.get(stage) == "manual":
                def wait_for_operator(current):
                    current["status"] = "waiting_input"
                    _event(current, stage, "waiting_input", "Waiting for operator to run or skip checkpoint")
                return mutate_state(state_path, wait_for_operator)
            if stage not in STAGE_BUILDERS:
                raise PipelineError(f"no executor registered for stage {stage}")
            if stage_state["status"] == "blocked_drift" and not drift_override:
                return _aggregate(state_path)
            if stage_state["status"] == "pending" and isinstance(executor, SystemExecutor) and not _apply_policy(state_path, stage):
                continue
            if stage_state["status"] == "pending":
                _initialize_stage(state_path, stage, snapshot_guard, executor)
            elif not _check_drift(state_path, stage, executor, override=drift_override):
                return _aggregate(state_path)
            _terminate_stale_child(state_path, stage)
            _reconcile_parts(state_path, stage)

            while True:
                paused = _pause_if_requested(state_path)
                if paused:
                    return paused
                state = load_state(state_path)
                stage_state = state["stages"][stage]
                unit = next((item for item in stage_state["units"] if item["status"] not in {"committed", "failed", "skipped_scope"}), None)
                if not unit:
                    break
                if unit.get("next_retry_at"):
                    retry_at = datetime.fromisoformat(unit["next_retry_at"].replace("Z", "+00:00"))
                    if retry_at > datetime.now(timezone.utc):
                        # a background run waits out a short back-off itself instead of parking the whole run
                        if not auto_wait or (retry_at - datetime.now(timezone.utc)).total_seconds() > MAX_AUTO_WAIT:
                            return _aggregate(state_path)
                        stopped = _wait_for_retry(state_path, retry_at)
                        if stopped:
                            return stopped
                items = _unit_items(state_path, stage, unit)
                allowed = _allowed_items(items, snapshot_guard, current_guard)
                if not allowed:
                    mutate_state(state_path, lambda current, seq=unit["seq"]: next(item for item in current["stages"][stage]["units"] if item["seq"] == seq).update(status="skipped_scope"))
                    continue

                def starting(current, seq=unit["seq"]):
                    owned = next(item for item in current["stages"][stage]["units"] if item["seq"] == seq)
                    owned["status"] = "running"
                    owned["attempt"] += 1
                    current["stages"][stage]["status"] = "running"
                    current["lease_owner"]["heartbeat_at"] = _utcnow()
                    _event(current, stage, "live", f"Running {owned['id']}")
                mutate_state(state_path, starting)
                unit = next(item for item in load_state(state_path)["stages"][stage]["units"] if item["seq"] == unit["seq"])
                try:
                    result = executor.execute(state_path, stage, unit, allowed)
                except UnitFailure as failure:
                    if _fail_unit(state_path, stage, unit["seq"], failure) == "waiting_rate_limit" and not auto_wait:
                        return _aggregate(state_path)
                    continue
                except Exception as exc:  # one unit's transport/IO error must not abort the whole run
                    failure = UnitFailure(f"{type(exc).__name__}: {exc}", retryable=True, retry_after=30)
                    if _fail_unit(state_path, stage, unit["seq"], failure) == "waiting_rate_limit" and not auto_wait:
                        return _aggregate(state_path)
                    continue
                result.rows = _in_scope_rows(result.rows, snapshot_guard, current_guard)
                _commit_unit(state_path, stage, unit, result)
                if on_progress:
                    on_progress(stage, "commit")

            _materialize(state_path, stage)
            state = load_state(state_path)
            has_errors = any(unit["status"] == "failed" for unit in state["stages"][stage]["units"]) or any(
                error.get("warning") and not error.get("info") for error in state["stages"][stage].get("errors", [])
            )
            def finish_stage(current):
                status = "completed_with_errors" if has_errors else "completed"
                current["stages"][stage]["status"] = status
                _event(current, stage, "done", f"Finished {stage.replace('_', ' ')}")
            mutate_state(state_path, finish_stage)
            if on_progress:
                on_progress(stage, "materialize")
            if state.get("target_stage") == stage:
                def pause_after_stage(current):
                    if current.get("kill_requested"):
                        current["status"] = "killed"
                        return
                    current["target_stage"] = None
                    current["status"] = "paused"
                    current["pause_requested"] = True
                    _event(current, stage, "paused", "Stage finished; waiting for the next node")
                latest = load_state(state_path)
                if any(latest["stages"][name]["status"] not in TERMINAL_STAGE_STATES for name in latest.get("stage_order", STAGES)):
                    return mutate_state(state_path, pause_after_stage)
        return _aggregate(state_path)
    finally:
        if "lease" in locals() and state_loaded:
            mutate_state(state_path, lambda current: current.update(lease_owner=None))
        if "lease" in locals():
            lease.__exit__(None, None, None)
