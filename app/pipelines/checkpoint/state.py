"""State schema, atomic checkpoint primitives, locks, and scope guard.

Everything here is imported by both the resume engine (`checkpoint.executor`)
and the five stage packages, so it lives below both in the dependency graph —
no stage package or executor module is imported from here.
"""

from __future__ import annotations

import contextlib
import fcntl
import fnmatch
import hashlib
import ipaddress
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import yaml

from app.workspaces import _atomic_write

SCHEMA_VERSION = 2
STAGES = (
    "discovery",          # subfinder, assetfinder, amass
    "liveness",           # dnsx (DNS) + httpx (HTTP probe, screenshots)
    "port_scan",          # naabu                      (policy-gated)
    "tech_fingerprint",   # whatweb (+ httpx tech from liveness)
    "cve_match",          # NVD, version-exact
    "takeover_scan",      # subzy on CNAME-to-third-party hosts (policy-gated)
    "asset_intel",        # wafw00f, tlsx SANs, asnmap, favicon clusters, shodan (passive/low volume)
    "cloud_assets",       # s3scanner + cloud_enum on the program keyword (contacts cloud providers only)
    "historical_urls",    # katana, gospider, hakrawler (crawl) + gau, waybackurls, cdx, theHarvester (archives)
    "dir_bruteforce",     # dirb + common.txt          (policy-gated)
    "content_fuzz",       # ffuf dirs + vhosts, auto-calibrated (policy-gated)
    "source_leaks",       # /.git /.env probes, git-dumper + gitleaks (policy-gated)
    "api_discovery",      # OpenAPI/Swagger, GraphQL (+graphw00f), actuator (policy-gated)
    "js_discovery",       # subjs
    "js_secret_mining",   # JS fetch + patterns + trufflehog3
    "js_endpoints",       # jsluice routes/params + exposed source maps
    "js_deep",            # jsluice secrets, retire.js, sourcemapper+gitleaks, dangling external script hosts
    "static_files",       # backups/dumps/archives/logs/keys served as static files, content-proven (policy-gated)
    "param_mining",       # ParamSpider; Arjun only when the policy allows
    "vuln_probes",        # dalfox XSS, open redirect, CORS on deduped parameter URLs (policy-gated)
    "cve_verify",         # nuclei, exact CVE templates (policy-gated)
    "misconfig_scan",     # nuclei                     (policy-gated)
    "fuzz_bypass",        # fuzzhttpbypass, 403/401 access-control bypass (policy-gated)
    "change_monitor",     # diff against the previous finished run of this target (zero network)
)
# Every registered stage runs by default; the policy-gated ones skip themselves when the program forbids scanning.
DEFAULT_STAGES = tuple(STAGES)
# The five stages every run had before 2026-11-17; legacy runs keep exactly these.
LEGACY_STAGES = ("discovery", "liveness", "historical_urls", "js_secret_mining", "misconfig_scan")
OUTPUT_FILES = {
    "discovery": "discovery.jsonl",
    "liveness": "liveness.jsonl",
    "cve_match": "cves.jsonl",
    "cve_verify": "cve-verified.jsonl",
    "port_scan": "ports.jsonl",
    "tech_fingerprint": "tech.jsonl",
    "historical_urls": "urls.jsonl",
    "dir_bruteforce": "dirs.jsonl",
    "js_discovery": "js-urls.jsonl",
    "js_secret_mining": "js-findings.jsonl",
    "param_mining": "params.jsonl",
    "misconfig_scan": "misconfig.jsonl",
    "fuzz_bypass": "bypass.jsonl",
    "takeover_scan": "takeover.jsonl",
    "asset_intel": "intel.jsonl",
    "cloud_assets": "cloud.jsonl",
    "content_fuzz": "content.jsonl",
    "source_leaks": "leaks.jsonl",
    "api_discovery": "api.jsonl",
    "js_endpoints": "js-endpoints.jsonl",
    "js_deep": "js-deep.jsonl",
    "static_files": "static-files.jsonl",
    "vuln_probes": "probes.jsonl",
    "change_monitor": "changes.jsonl",
}
TERMINAL_STAGE_STATES = {"completed", "completed_with_errors", "failed", "skipped"}
ACTIVE_RUN_STATES = {"pending", "running", "paused", "waiting_input", "waiting_rate_limit", "blocked_scope", "blocked_drift"}
DEFAULT_CHUNKS = {"liveness": 500, "port_scan": 100, "cve_match": 20, "cve_verify": 5, "tech_fingerprint": 50, "dir_bruteforce": 1, "js_discovery": 50, "param_mining": 1, "historical_urls": 500, "js_secret_mining": 100, "misconfig_scan": 20, "fuzz_bypass": 1,
                  "takeover_scan": 50, "asset_intel": 25, "cloud_assets": 1, "content_fuzz": 1, "source_leaks": 5, "api_discovery": 5, "js_endpoints": 25,
                  "vuln_probes": 10, "change_monitor": 1, "js_deep": 10, "static_files": 20}
MAX_ATTEMPTS = 3


class PipelineError(RuntimeError):
    """Invalid or unsafe pipeline state."""


class ScopeBlocked(PipelineError):
    """The requested target is not authorized by the supplied scope."""


class ExecutorBusy(PipelineError):
    """Another process owns the executor lease."""


class SimulatedInterruption(BaseException):
    """Test-only crash signal that deliberately bypasses normal error handling."""


class UnitFailure(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = False, retry_after: int = 0):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


@dataclass
class UnitResult:
    rows: list[dict | str] = field(default_factory=list)
    next_cursor: str | None = None
    warnings: list[str] = field(default_factory=list)


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _safe_slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "target"


def _normalize_host(value: str) -> str:
    parsed = urlparse(value if "://" in value else f"//{value}")
    return (parsed.hostname or value.split("/")[0]).strip(". ").lower()


# Hosts that only appear in scope text as a link to the program's *app listing*, never as a target.
STORE_HOSTS = {"play.google.com", "itunes.apple.com", "apps.apple.com", "testflight.apple.com"}
_APP_ID = re.compile(r"^(?:com|org|net|io|me|app)\.[a-z0-9_-]+\.[a-z0-9_.-]+$")  # reverse-DNS app ids, e.g. com.skypicker.main


def _not_a_target(value: str) -> bool:
    host = _normalize_host(value.lstrip("*."))
    return host in STORE_HOSTS or bool(_APP_ID.match(host))


def parse_scope_entries(scope_text: str) -> list[str]:
    """Extract only explicit URL/host/wildcard tokens from the program scope text."""
    entries = []
    pattern = re.compile(r"(?:https?://[^\s,;]+|\*\.[A-Za-z0-9.-]+|(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}|(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2})?)")
    for match in pattern.finditer(scope_text or ""):
        value = match.group(0).rstrip(".)]}*\"'")  # trailing markdown bold (`host**`) and quotes are not part of the host
        if value and not _not_a_target(value):
            entries.append(value)
    return sorted(set(entries))


def scope_excludes(scope_out_text: str, workspace: str | Path) -> list[str]:
    """Out-of-scope host patterns (fnmatch style, `*` allowed anywhere).

    Sources: scope.yaml `out_of_scope` (authoritative) and bullets of the portal's scope_out text that
    start with a URL or a `*` pattern. Plain-word bullets are never read as hosts, so a prose rule can
    not accidentally exclude (or include) a domain.
    """
    patterns: set[str] = set()

    def add(raw: str) -> None:
        token = raw.strip().strip("`'\"").replace("\\", "")
        token = re.sub(r"^[a-z]+://", "", token, flags=re.I).split("/")[0].strip(". ").lower()
        if token and "." in token and re.fullmatch(r"[a-z0-9*_.-]+", token):
            patterns.add(token)

    for line in (scope_out_text or "").splitlines():
        match = re.match(r"^\s*[-*+]\s+(\S+)", line)
        if match and re.match(r"^(?:https?://|\\?\*)", match.group(1), re.I):
            add(match.group(1))
    for name in ("scope.yaml", "scope.generated.yaml"):
        path = Path(workspace) / name
        if path.is_file():
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError:
                continue
            for item in data.get("out_of_scope") or data.get("scope_out") or []:
                if isinstance(item, str):
                    add(item.split("#")[0])
    return sorted(patterns)


def scope_entries(scope_text: str, workspace: str | Path) -> list[str]:
    """Resolve authoritative DB scope, falling back to workspace scope files."""
    entries = parse_scope_entries(scope_text)
    if entries:
        return entries
    workspace = Path(workspace)
    for name in ("scope.yaml", "scope.generated.yaml"):
        path = workspace / name
        if not path.is_file():
            continue
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        scoped = data.get("in_scope") or data.get("scope_in") or []
        entries = parse_scope_entries("\n".join(scoped) if isinstance(scoped, list) else str(scoped))
        if entries:
            return entries
    for name in ("Scope.txt", "scope.txt", "scope", "scope.md"):
        path = workspace / name
        if path.is_file() and (entries := parse_scope_entries(path.read_text(encoding="utf-8"))):
            return entries
    return []


def scope_targets(entries: Iterable[str]) -> list[str]:
    """Turn in-scope wildcard/domain/URL entries into unique pipeline seed hosts.

    A host already covered by a wildcard root in the same scope (`*.kiwi.com` covers `www.kiwi.com`)
    is dropped: the root run discovers and probes it, so a second run would only double the requests.
    """
    targets, roots = [], set()
    for entry in entries:
        text = str(entry).strip()
        host = _normalize_host(text.removeprefix("*."))
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if "." in host:
                targets.append(host)
                if text.startswith("*."):
                    roots.add(host)
    return sorted({host for host in targets if not any(host.endswith(f".{root}") for root in roots)})


def create_scope_runs(
    workspace: str | Path,
    program_id: int,
    scope_text: str,
    workflow: list[dict] | None = None,
    force_new: bool = False,
    selected_tool: str | None = None,
    exclude: Iterable[str] = (),
) -> list[tuple[Path, dict, bool]]:
    """Create or attach runs for every domain and URL already authorized by scope."""
    entries = scope_entries(scope_text, workspace)
    guard = ScopeGuard(entries, exclude)
    targets = [target for target in scope_targets(entries) if guard.allows(target)]
    if not targets:
        raise ScopeBlocked("No in-scope wildcard domains or URLs are available for this pipeline.")
    return [create_run(workspace, program_id, target, entries, workflow=workflow, force_new=force_new, selected_tool=selected_tool, exclude=exclude)
            for target in targets]


class ScopeGuard:
    """Small, explicit hostname guard; plain hosts are exact, wildcards include descendants.

    `exclude` holds out-of-scope patterns (fnmatch, `*` anywhere) and always wins over `entries`.
    """

    def __init__(self, entries: Iterable[str], exclude: Iterable[str] = ()):
        self.entries = tuple(sorted({str(entry).strip() for entry in entries if str(entry).strip()}))
        self.exclude = tuple(sorted({str(item).strip().lower() for item in exclude if str(item).strip()}))

    def _excluded(self, host: str) -> bool:
        return any(fnmatch.fnmatchcase(host, pattern) or (pattern.startswith("*.") and host == pattern[2:]) for pattern in self.exclude)

    def allows(self, value: str) -> bool:
        host = _normalize_host(value)
        if self._excluded(host):
            return False
        for entry in self.entries:
            candidate = entry.strip().lstrip("- ")
            if not candidate or candidate.startswith("#"):
                continue
            scoped = _normalize_host(candidate[2:] if candidate.startswith("*.") else candidate)
            if candidate.startswith("*.") and host.endswith(f".{scoped}"):
                return True
            if host == scoped:
                return True
        return False

    def snapshot(self) -> dict:
        return {"entries": list(self.entries), **({"exclude": list(self.exclude)} if self.exclude else {})}

    @property
    def digest(self) -> str:
        return _sha256_bytes(_json(self.snapshot()).encode())


@contextlib.contextmanager
def _lock(path: Path, *, blocking: bool = True):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+") as handle:
        operation = fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB)
        try:
            fcntl.flock(handle, operation)
        except BlockingIOError as exc:
            raise ExecutorBusy(f"executor lease is already held: {path.name}") from exc
        try:
            yield handle
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _state_lock_path(state_path: Path) -> Path:
    return state_path.with_suffix(".state.lock")


def _exec_lock_path(state_path: Path) -> Path:
    return state_path.with_suffix(".exec.lock")


def _run_dir(state_path: Path, state: dict | None = None) -> Path:
    run_id = state["run_id"] if state else state_path.stem
    return state_path.parent.parent / run_id


def load_state(state_path: str | Path) -> dict:
    path = Path(state_path)
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PipelineError(f"cannot load pipeline state {path}: {exc}") from exc
    if state.get("schema_version") != SCHEMA_VERSION or state.get("run_id") != path.stem:
        raise PipelineError(f"invalid pipeline state schema or run id: {path}")
    if not state.get("stages") or set(state.get("stages", {})) != set(state.get("stage_order", STAGES)):
        raise PipelineError(f"pipeline state has an invalid stage map: {path}")
    return state


def mutate_state(state_path: str | Path, mutation: Callable[[dict], None]) -> dict:
    path = Path(state_path)
    with _lock(_state_lock_path(path)):
        state = load_state(path)
        mutation(state)
        state["state_seq"] += 1
        state["updated_at"] = _utcnow()
        _atomic_write(path, _json(state) + "\n")
        return state


def control_run(state_path: str | Path, action: str, stage: str | None = None, *, single_stage: bool = False) -> dict:
    """Apply a pipeline control to the durable manifest before touching a child."""
    if action not in {"run", "skip", "stop", "kill", "resume"}:
        raise ValueError("invalid pipeline action")

    def change(state):
        if action in {"run", "skip"}:
            if state["status"] not in {"waiting_input", "paused", "pending"} or state.get("lease_owner"):
                raise ValueError("stop the pipeline before changing a stage")
            if single_stage and state.get("target_stage") and not state.get("pause_requested") and not (state["status"] == "waiting_input" and stage == state["target_stage"]):
                raise ValueError("a stage is already queued")
            next_stage = next((name for name in state.get("stage_order", STAGES)
                               if state["stages"][name]["status"] not in TERMINAL_STAGE_STATES), None)
            if not stage or stage not in state["stages"] or state["stages"][stage]["status"] != "pending" or (not single_stage and stage != next_stage):
                raise ValueError("only a pending stage can be run or skipped")
            if action == "run" and stage in STAGES and not single_stage:
                raise ValueError("registered stages run through the executor")
            if action == "skip" and stage in OUTPUT_FILES:
                output = _run_dir(Path(state_path), state) / OUTPUT_FILES[stage]
                if not output.exists():
                    _atomic_write(output, "")
            if action == "run" and stage in STAGES:
                state["target_stage"] = stage
                state["status"] = "pending"
                state["pause_requested"] = False
            else:
                state["stages"][stage]["status"] = "completed" if action == "run" else "skipped"
                finished = all(item["status"] in TERMINAL_STAGE_STATES for item in state["stages"].values())
                if finished:
                    state["status"] = "completed" if all(item["status"] in {"completed", "skipped"} for item in state["stages"].values()) else "completed_with_errors"
                else:
                    state["status"] = "paused" if single_stage else "pending"
                state["pause_requested"] = single_stage and not finished
                if single_stage:
                    state["target_stage"] = None
                if finished:
                    state["completed_at"] = _utcnow()
            _message = f"{action.title()} {stage}"
        elif action == "stop":
            if state["status"] in {"completed", "completed_with_errors", "failed", "killed"}:
                raise ValueError("pipeline is already terminal")
            state["pause_requested"] = True
            if not state.get("lease_owner"):
                state["status"] = "paused"
            _message = "Stop requested after current work unit"
        elif action == "kill":
            if state["status"] in {"completed", "completed_with_errors", "failed", "killed"}:
                raise ValueError("pipeline is already terminal")
            state["kill_requested"] = True
            state["status"] = "killed"
            _message = "Kill requested"
        else:
            if state["status"] not in {"paused", "waiting_input", "waiting_rate_limit", "blocked_drift", "blocked_scope"}:
                raise ValueError("pipeline is not resumable in its current state")
            state["pause_requested"] = False
            state["kill_requested"] = False
            state["status"] = "pending"
            if single_stage:
                if not stage or stage not in state["stages"] or state["stages"][stage]["status"] in TERMINAL_STAGE_STATES:
                    raise ValueError("only an unfinished stage can be resumed")
                state["target_stage"] = stage
            else:
                state["target_stage"] = None
            _message = "Resume requested"
        state.setdefault("activity", []).append({"at": _utcnow(), "stage": stage or "pipeline", "status": state["status"], "message": _message})
        state["activity"] = state["activity"][-100:]

    updated = mutate_state(state_path, change)
    if action == "kill" and (updated.get("lease_owner") or {}).get("host") == socket.gethostname():
        for detail in updated["stages"].values():
            for unit in detail.get("units", []):
                pid, pgid = unit.get("pid"), unit.get("pgid")
                if unit.get("status") == "running" and unit.get("lease_generation") == updated["lease_owner"].get("generation") and pid and pgid:
                    try:
                        if os.getpgid(pid) == pgid:
                            os.killpg(pgid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
    return updated


def _write_snapshot(path: Path, rows: Iterable[dict | str]) -> tuple[str, int]:
    materialized = []
    for row in rows:
        materialized.append(row if isinstance(row, str) else _json(row))
    content = "\n".join(materialized) + ("\n" if materialized else "")
    _atomic_write(path, content)
    return _sha256_bytes(content.encode()), len(materialized)


def _write_part(path: Path, rows: list[dict | str]) -> tuple[str, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [row if isinstance(row, str) else _json(row) for row in rows]
    content = "\n".join(lines) + ("\n" if lines else "")
    _atomic_write(path, content)
    return _sha256_bytes(content.encode()), len(lines)


def _read_snapshot(run_dir: Path, relative: str) -> list[dict | str]:
    path = run_dir / relative
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            rows.append(line)
    return rows


def _chunk_units(rows: list, size: int, *, source: str | None = None) -> list[dict]:
    units = []
    for seq, start in enumerate(range(0, len(rows), max(size, 1)), 1):
        end = min(start + max(size, 1), len(rows))
        payload = rows[start:end]
        unit = {
            "seq": seq,
            "id": f"{source or 'chunk'}:{seq}",
            "input_start": start,
            "input_end": end,
            "input_sha256": _sha256_bytes(_json(payload).encode()),
            "status": "pending",
            "attempt": 0,
            "retry_after": None,
            "next_retry_at": None,
            "output_part": None,
            "output_sha256": None,
            "rows": 0,
            "committed_at": None,
        }
        if source:
            unit["source"] = source
        units.append(unit)
    return units


def create_run(
    workspace: str | Path,
    program_id: int,
    target: str,
    scope_entries: Iterable[str],
    *,
    chunks: dict[str, int] | None = None,
    workflow: list[dict] | None = None,
    force_new: bool = False,
    selected_tool: str | None = None,
    exclude: Iterable[str] = (),
) -> tuple[Path, dict, bool]:
    """Create a scoped run, attaching to an active one unless a fresh run is requested."""
    workspace = Path(workspace).resolve()
    target = _normalize_host(target)
    guard = ScopeGuard(scope_entries, exclude)
    if not guard.allows(target):
        raise ScopeBlocked(f"target is not explicitly in scope: {target}")
    default_workflow = workflow is None
    if workflow is None:
        workflow = [{"name": name, "phase": "recon", "kind": "recon"} for name in DEFAULT_STAGES]
    if not isinstance(workflow, list):
        raise ValueError("workflow must be a list of stages")
    names = [item.get("name") for item in workflow if isinstance(item, dict)]
    if len(names) != len(workflow) or any(not isinstance(name, str) for name in names) or len(set(names)) != len(names) or not names or len(names) > 40:
        raise ValueError("workflow must contain 1 to 40 unique stages")
    for item in workflow:
        if set(item) != {"name", "phase", "kind"}:
            raise ValueError("each stage needs only name, phase, and kind")
        name, phase, kind = item["name"], item.get("phase"), item.get("kind")
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name):
            raise ValueError("stage names must be lowercase identifiers up to 40 characters")
        if not isinstance(phase, str) or not isinstance(kind, str):
            raise ValueError("stage phase and kind must be strings")
        if phase not in {"pre_recon", "recon", "post_recon", "custom"} or kind not in {"recon", "manual"}:
            raise ValueError("invalid stage phase or kind")
        if (kind == "recon") != (name in STAGES and phase == "recon"):
            raise ValueError("built-in recon stages must use their registered names and phase")
    recon_names = [name for name in names if name in STAGES]
    if selected_tool:
        from .executor import RUNNABLE_TOOLS
        if len(names) != 1 or selected_tool not in RUNNABLE_TOOLS.get(names[0], ()):
            raise ValueError("tool must belong to its single registered stage")
    elif recon_names and recon_names != [name for name in STAGES if name in recon_names]:
        raise ValueError("recon stages must appear in their registered order")
    pipeline_dir = workspace / "pipelines" / ".state"
    pipeline_dir.mkdir(parents=True, exist_ok=True)
    start_lock = pipeline_dir / f".start-{program_id}-{hashlib.sha256(target.encode()).hexdigest()[:16]}.lock"
    with _lock(start_lock):
        for candidate in [] if force_new and not selected_tool else [*sorted(pipeline_dir.glob("*.json")), *sorted((workspace / "recon" / ".pipeline").glob("*.json"))]:
            existing = load_state(candidate)
            if existing["program_id"] == program_id and existing["target"] == target and existing["status"] in ACTIVE_RUN_STATES:
                if selected_tool:
                    if existing.get("selected_tool") == selected_tool:
                        return candidate, existing, False
                    continue
                legacy = [{"name": name, "phase": "recon", "kind": "recon"} for name in LEGACY_STAGES]
                if default_workflow or existing.get("workflow", legacy) == workflow:
                    return candidate, existing, False
                raise PipelineError(f"active pipeline for {target} uses a different workflow")

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        run_id = f"{_safe_slug(target)}-{stamp}-{secrets.token_hex(4)}"
        state_path = pipeline_dir / f"{run_id}.json"
        run_dir = pipeline_dir.parent / run_id
        inputs = run_dir / "inputs"
        inputs.mkdir(parents=True)
        (run_dir / ".parts").mkdir()
        scope_path = inputs / "scope.snapshot.json"
        _atomic_write(scope_path, _json(guard.snapshot()) + "\n")
        now = _utcnow()
        stage_map = {
            name: {
                "status": "pending",
                "input_snapshot": None,
                "last_committed_seq": 0,
                "units": [],
                "output_file": OUTPUT_FILES.get(name),
                "output_sha256": None,
                "count": 0,
            }
            for name in names
        }
        state = {
            "schema_version": SCHEMA_VERSION,
            "state_seq": 0,
            "run_id": run_id,
            "program_id": int(program_id),
            "target": target,
            "selected_tool": selected_tool,
            "workflow": workflow,
            "stage_order": names,
            "scope_snapshot_sha256": _sha256_file(scope_path),
            "started_at": now,
            "updated_at": now,
            "completed_at": None,
            "status": "pending",
            "pause_requested": False,
            "kill_requested": False,
            "activity": [{"at": now, "stage": "pipeline", "status": "pending", "message": f"Queued {target} from program scope"}],
            "lease_owner": None,
            "chunk_sizes": {**DEFAULT_CHUNKS, **(chunks or {})},
            "stages": stage_map,
            "sync": {
                "push": {
                    kind: {"chunk_seq": 0, "row_offset": 0, "last_batch_sha256": None}
                    for kind in ("recon", "assets", "endpoints")
                },
                "pull": {"portal_revision": None, "mirror_sha256": None, "pulled_at": None},
            },
            "ai_assist": {"js_triage": {"status": "not_started", "triaged_count": 0, "candidate_count": 0}},
        }
        _atomic_write(state_path, _json(state) + "\n")
        return state_path, state, True


# The recon binaries (`go install`/`pipx`/`cargo install` targets) live under
# per-user tool dirs that a service manager's PATH typically excludes (confirmed
# on this host: systemd unit PATH is venv+/usr/{,local/}{s,}bin only, no ~/.go,
# ~/.local, or ~/.cargo). Search these in addition to the inherited PATH so a
# real system PATH still takes priority.
_TOOL_DIRS = (
    Path.home() / "go" / "bin",
    Path.home() / ".go" / "bin",
    Path("/root/go/bin"),
    Path("/usr/local/go/bin"),
    Path.home() / ".cargo" / "bin",
    Path.home() / ".local" / "bin",
    Path("/usr/local/sbin"), Path("/usr/local/bin"),
    Path("/usr/sbin"), Path("/usr/bin"), Path("/sbin"), Path("/bin"),
)
_TOOL_SEARCH_PATH = os.pathsep.join([os.environ.get("PATH", ""), *(str(p) for p in _TOOL_DIRS)])


def _binary(name: str) -> str | None:
    if name == "httpx":
        # /usr/bin/httpx on Kali is the unrelated Python HTTP client CLI, not
        # ProjectDiscovery's httpx — the go-installed one must win explicitly,
        # since a plain PATH search would hit the wrong binary first.
        preferred = Path.home() / ".go" / "bin" / "httpx"
        if preferred.exists():
            return str(preferred)
    return shutil.which(name, path=_TOOL_SEARCH_PATH)


def stage_display_status(status: str) -> str:
    """Map a stage's internal status to its UI label.

    A stage where a unit permanently failed (stderr-backed) never actually
    reaches a "failed" stage status in practice — `_fail_unit` keeps the stage
    "running" for the remaining units and `finish_stage` lands it on
    "completed_with_errors" once done. That used to render identically to a
    fully clean "completed" stage ("Done"), hiding a crashed tool (e.g. amass
    exiting non-zero) behind a green-looking status. Route both the (reachable)
    "completed_with_errors" and the (defensive) "failed" cases to "Failed" so
    they render distinctly from a genuinely blocked stage
    ("blocked_scope"/"blocked_drift", which stays "Skipped") and from a
    missing-binary tool (handled separately by the per-tool "Skipped" check).
    """
    if status == "completed":
        return "Done"
    if status in {"running", "waiting_rate_limit"}:
        return "Live"
    if status in {"completed_with_errors", "failed"}:
        return "Failed"
    if status in {"blocked_scope", "blocked_drift", "skipped"}:
        return "Skipped"
    return "Pending"


def _binary_fingerprint(name: str) -> dict:
    path = _binary(name)
    if not path:
        return {"name": name, "path": None, "version": "missing"}
    version = "unknown"
    for flag in ("-version", "--version", "version"):
        try:
            result = subprocess.run([path, flag], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            continue
        text = (result.stdout or result.stderr).strip().splitlines()
        if text:
            version = text[0][:300]
            break
    stat = Path(path).stat()
    return {"name": name, "path": path, "version": version, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def _record_process(state_path: Path, stage: str, seq: int, process: subprocess.Popen):
    def update(state):
        unit = next(item for item in state["stages"][stage]["units"] if item["seq"] == seq)
        unit["pid"] = process.pid
        unit["pgid"] = os.getpgid(process.pid)
        unit["lease_generation"] = state["lease_owner"]["generation"]

    mutate_state(state_path, update)


def _run_command_inner(state_path: Path, stage: str, unit: dict, args: list[str], *, input_text: str | None = None, timeout: int = 600, cwd: Path | None = None) -> list[str]:
    if not args[0]:
        raise UnitFailure(f"{Path(args[0] or 'tool').name} is not installed")
    try:
        process = subprocess.Popen(
            args,
            stdin=subprocess.PIPE if input_text is not None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
            cwd=cwd,
        )
    except OSError as exc:
        raise UnitFailure(f"cannot start {args[0]}: {exc}") from exc
    _record_process(state_path, stage, unit["seq"], process)
    try:
        stdout, stderr = process.communicate(input=input_text, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait()
        raise UnitFailure(f"{Path(args[0]).name} timed out", retryable=True, retry_after=60) from exc
    if process.returncode:
        message = stderr.strip()[-1000:] or f"exit {process.returncode}"
        retryable = process.returncode in {28, 75} or "429" in message or "rate limit" in message.lower()
        raise UnitFailure(message, retryable=retryable, retry_after=60 if retryable else 0)
    return [line.strip() for line in stdout.splitlines() if line.strip()]


# Tools that eat CPU/RAM/disk (Chromium for screenshots, big crawls, brute force, template engines). Only a couple may
# run at once across ALL pipelines and programs, so starting ten programs never means ten Chromiums.
_HEAVY_TOOLS = {"amass", "nuclei", "katana", "naabu", "dirb", "arjun", "theharvester", "fuzzhttpbypass", "fuzzhttpbypass.py", "ffuf", "puredns", "dalfox", "git-dumper", "cloud_enum", "gospider", "hakrawler"}


def _is_heavy(args: list[str]) -> bool:
    name = Path(args[0] or "").name.lower()
    return name in _HEAVY_TOOLS or (name == "httpx" and "-ss" in args)


@contextlib.contextmanager
def _heavy_slot(args: list[str]):
    """Cross-process semaphore (flock on N files). Waits for machine headroom first, then for a free slot."""
    from ..resources import INSTANCE, heavy_slots, wait_for_headroom

    slots = heavy_slots()
    if not slots or not _is_heavy(args):
        yield
        return
    wait_for_headroom()
    directory = Path(os.environ.get("BB_SLOTS_DIR", INSTANCE / "slots"))
    directory.mkdir(parents=True, exist_ok=True)
    handle = None
    while handle is None:
        for index in range(slots):
            candidate = (directory / f"heavy.{index}.lock").open("a+")
            try:
                fcntl.flock(candidate, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                candidate.close()
                continue
            handle = candidate
            break
        else:
            time.sleep(2)
    try:
        yield
    finally:
        fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()


def _run_command(state_path: Path, stage: str, unit: dict, args: list[str], **kwargs) -> list[str]:
    with _heavy_slot(args):
        return _run_command_inner(state_path, stage, unit, args, **kwargs)


def _http_text(url: str, *, headers: dict | None = None, timeout: int = 30) -> str:
    try:
        with urlopen(Request(url, headers={"User-Agent": "bb-huge-recon/1", **(headers or {})}), timeout=timeout) as response:
            return response.read().decode("utf-8", "replace")
    except HTTPError as exc:
        retry = int(exc.headers.get("Retry-After", "60")) if exc.code in {429, 503} else 0
        raise UnitFailure(f"HTTP {exc.code} for {url}", retryable=bool(retry), retry_after=retry) from exc
    except URLError as exc:
        raise UnitFailure(f"fetch failed for {url}: {exc.reason}", retryable=True, retry_after=60) from exc
    except OSError as exc:  # a server that accepts then stalls/resets raises TimeoutError from read(), not URLError
        raise UnitFailure(f"fetch failed for {url}: {exc}", retryable=True, retry_after=30) from exc


def _redact(value: str) -> str:
    if len(value) <= 8:
        return "*" * len(value)
    return value[:4] + "*" * min(16, len(value) - 8) + value[-4:]
