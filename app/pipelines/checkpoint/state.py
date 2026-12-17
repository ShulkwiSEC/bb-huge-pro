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
import threading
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
# True dependency order: a stage only ever reads stages above it. Keep STAGE_REQUIRES / STAGE_SOFT below in step.
STAGES = (
    "discovery",          # subfinder, assetfinder, amass
    "liveness",           # dnsx (DNS) + httpx (HTTP probe, screenshots)
    "port_scan",          # naabu                      (policy-gated)
    "tech_fingerprint",   # whatweb (+ httpx tech from liveness)
    "asset_intel",        # wafw00f, tlsx SANs, asnmap, favicon clusters, shodan (passive/low volume)
    "takeover_scan",      # subzy on CNAME-to-third-party hosts (policy-gated)
    "cve_match",          # NVD, version-exact
    "historical_urls",    # katana, gospider, hakrawler (crawl) + gau, waybackurls, cdx, theHarvester (archives)
    "js_discovery",       # subjs
    "dir_bruteforce",     # dirb + common.txt          (policy-gated)
    "content_fuzz",       # ffuf dirs + vhosts, auto-calibrated (policy-gated)
    "api_discovery",      # OpenAPI/Swagger, GraphQL (+graphw00f), actuator (policy-gated)
    "source_leaks",       # /.git /.env probes, git-dumper + gitleaks (policy-gated)
    "js_endpoints",       # jsluice routes/params + exposed source maps
    "js_secret_mining",   # JS fetch + patterns + trufflehog3
    "js_deep",            # jsluice secrets, retire.js, sourcemapper+gitleaks, dangling external script hosts
    "static_files",       # backups/dumps/archives/logs/keys served as static files, content-proven (policy-gated)
    "param_mining",       # ParamSpider; Arjun only when the policy allows
    "vuln_probes",        # dalfox XSS, open redirect, CORS on deduped parameter URLs (policy-gated)
    "cve_verify",         # nuclei, exact CVE templates (policy-gated)
    "misconfig_scan",     # nuclei                     (policy-gated)
    "fuzz_bypass",        # fuzzhttpbypass, 403/401 access-control bypass (policy-gated)
    "cloud_assets",       # s3scanner + cloud_enum on the program keyword (contacts cloud providers only)
    "change_monitor",     # diff against the previous finished run of this target (zero network)
)
# Hard requirement: the stage is meaningless without the upstream output (executor seeds it from the latest finished run of the
# same target, else blocks the stage as `blocked_upstream`). Soft: read when present, the stage still runs without it.
STAGE_REQUIRES = {
    "discovery": (), "liveness": ("discovery",), "port_scan": ("liveness",), "tech_fingerprint": ("liveness",),
    "asset_intel": ("liveness",), "takeover_scan": ("liveness",), "cve_match": ("liveness",), "historical_urls": (),
    "js_discovery": ("liveness",), "dir_bruteforce": ("liveness",), "content_fuzz": ("liveness",), "api_discovery": ("liveness",),
    "source_leaks": ("liveness",), "js_endpoints": ("js_discovery",), "js_secret_mining": (), "js_deep": ("js_discovery",),
    "static_files": (), "param_mining": ("liveness",), "vuln_probes": (), "cve_verify": ("cve_match",),
    "misconfig_scan": ("liveness",), "fuzz_bypass": ("liveness",), "cloud_assets": (), "change_monitor": (),
}
STAGE_SOFT = {
    "liveness": (), "port_scan": (), "tech_fingerprint": ("port_scan",), "asset_intel": ("tech_fingerprint",), "takeover_scan": (),
    "cve_match": ("tech_fingerprint", "port_scan"), "historical_urls": ("liveness", "discovery"), "js_discovery": ("historical_urls",),
    "dir_bruteforce": (), "content_fuzz": (), "api_discovery": (), "source_leaks": (), "js_endpoints": ("historical_urls",),
    "js_secret_mining": ("historical_urls", "js_discovery"), "js_deep": ("js_endpoints", "historical_urls"),
    "static_files": ("historical_urls", "dir_bruteforce", "content_fuzz", "js_discovery"), "param_mining": ("historical_urls",),
    "vuln_probes": ("param_mining", "historical_urls"), "cve_verify": ("tech_fingerprint",), "misconfig_scan": ("tech_fingerprint",),
    "fuzz_bypass": ("dir_bruteforce", "content_fuzz"), "cloud_assets": (), "change_monitor": tuple(STAGES[:-1]), "discovery": (),
}
# A stage whose upstream finished (or was skipped on purpose) in this run.
OK_STAGE_STATES = {"completed", "completed_with_errors", "skipped"}


def _check_dag() -> None:
    index = {name: i for i, name in enumerate(STAGES)}
    assert set(STAGE_REQUIRES) == set(STAGES) == set(STAGE_SOFT), "STAGE_REQUIRES/STAGE_SOFT must cover exactly STAGES"
    for name in STAGES:
        for upstream in (*STAGE_REQUIRES[name], *STAGE_SOFT[name]):
            assert index[upstream] < index[name], f"{name} reads {upstream}, which runs later"


_check_dag()


def missing_requirements(names: Iterable[str]) -> dict[str, list[str]]:
    """{stage: [hard-required stages not in `names`]} for a candidate workflow; empty when the workflow is dependency-complete."""
    chosen = set(names)
    return {name: [req for req in STAGE_REQUIRES.get(name, ()) if req not in chosen] for name in names if any(req not in chosen for req in STAGE_REQUIRES.get(name, ()))}


# Every registered stage runs by default; the policy-gated ones skip themselves when the program forbids scanning.
DEFAULT_STAGES = tuple(STAGES)
# The five stages every run had before 2026-11-17; legacy runs keep exactly these.
LEGACY_STAGES = ("discovery", "liveness", "historical_urls", "js_secret_mining", "misconfig_scan")

PIPELINE_PLANS = {
    "full": {
        "id": "full",
        "name": "Full Scan",
        "label": "Full Scan",
        "description": "Comprehensive 6-phase scan: subdomain discovery, DNS/HTTP probing, fingerprinting, deep crawling, JS/param mining, and vulnerability probes.",
        "stages": list(DEFAULT_STAGES),
    },
    "lightweight": {
        "id": "lightweight",
        "name": "Lightweight Scan",
        "label": "Lightweight",
        "description": "Fast & non-intrusive: passive subdomain discovery, DNS resolution, HTTP probing, WhatWeb tech fingerprinting, passive WAF/TLS intel, and CVE version matching.",
        "stages": [name for name in STAGES if name in {"discovery", "liveness", "tech_fingerprint", "asset_intel", "cve_match", "change_monitor"}],
    },
}
assert not any(missing_requirements(plan["stages"]) for plan in PIPELINE_PLANS.values()), "a plan omits a hard-required stage"

# Phases are contiguous slices of STAGES, each starting at `first`: every stage is in exactly one phase and phase order == run order.
_PHASE_DEFS = (
    ("discovery", "Phase 1: Subdomain Discovery", "Discovery", "Passive and active subdomain enumeration and host asset discovery.", "discovery"),
    ("liveness", "Phase 2: Liveness & HTTP Probing", "Liveness", "DNS resolution, HTTP probing, web status codes, page titles, and visual screenshots.", "liveness"),
    ("fingerprint", "Phase 3: Service & Tech Fingerprinting", "Fingerprinting", "Port scanning, web server/framework fingerprinting, WAF/TLS/ASN intel, subdomain takeover, and CVE version matching.", "port_scan"),
    ("crawling", "Phase 4: Content & URL Discovery", "Crawling", "Deep web crawling, historical archive extraction, JS discovery, directory bruteforcing, content fuzzing, API discovery, and source leaks.", "historical_urls"),
    ("mining", "Phase 5: Deep Analysis & Mining", "Mining", "JavaScript endpoint extraction, secret mining, sourcemap auditing, static files, and parameter mining.", "js_endpoints"),
    ("vulnerabilities", "Phase 6: Vulnerability & Misconfig Probing", "Vulnerability Probing", "Parameter vulnerability probes, CVE verification, Nuclei scans, 403 bypass, cloud assets, and diff monitoring.", "vuln_probes"),
)
_PHASE_STARTS = [STAGES.index(item[4]) for item in _PHASE_DEFS]
assert _PHASE_STARTS[0] == 0 and _PHASE_STARTS == sorted(set(_PHASE_STARTS))
PIPELINE_PHASES = [
    {"id": pid, "name": name, "short_name": short, "description": text, "stages": list(STAGES[start:end])}
    for (pid, name, short, text, _), start, end in zip(_PHASE_DEFS, _PHASE_STARTS, [*_PHASE_STARTS[1:], len(STAGES)])
]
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
# PipelineJob.status adds `queued` (waiting for the worker): kill/pause must reach those too, or the worker starts them anyway.
ACTIVE_JOB_STATES = ACTIVE_RUN_STATES | {"queued"}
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


class OperatorStop(BaseException):
    """The operator asked this run to pause (`kind="pause"`) or die (`kind="kill"`).

    A BaseException on purpose: stage code's `except UnitFailure` / `except Exception` must never swallow it. The executor
    maps it to killed/paused and puts the interrupted unit back to pending without consuming an attempt.
    """

    def __init__(self, kind: str = "kill", message: str = ""):
        super().__init__(message or f"operator {kind}")
        self.kind = kind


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


ASSETS_FILENAME = "assets.generated.txt"


def asset_targets(workspace: str | Path) -> list[str]:
    """Pipeline seed hosts from the program's DB-generated asset inventory
    (`assets.generated.txt`, written by `app.workspaces.sync_program_workspace`).

    Deliberately separate from `scope_entries`/`scope_targets`: scope.yaml/Scope.txt
    state what a program *authorizes* testing on and barely ever changes; this file is
    the living list of what recon has actually found, regenerated from the `Asset`
    table on every sync. Mixing the two (writing Asset rows straight out of scope text)
    is what used to make Inspectiv's "domains" sync silently create assets with no
    hostname validation — this loader only ever reads the DB-validated mirror.
    """
    path = Path(workspace) / ASSETS_FILENAME
    if not path.is_file():
        return []
    hosts = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        host = _normalize_host(text)
        if host and host not in hosts:
            hosts.append(host)
    return sorted(hosts)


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
    """Create or attach runs for every domain and URL already authorized by scope.

    Seed hosts come from the asset inventory (`assets.generated.txt`) when the program
    already has one — it's the living "what have we found" list. A brand-new program
    has none yet, so this falls back to the bare roots parsed out of scope text itself.
    Either way, `guard` (built from scope.yaml/Scope.txt/Out-of-Scope.txt alone) is the
    sole authority on what's actually allowed to run.
    """
    entries = scope_entries(scope_text, workspace)
    guard = ScopeGuard(entries, exclude)
    seeds = asset_targets(workspace) or scope_targets(entries)
    targets = [target for target in seeds if guard.allows(target)]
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


# --------------------------------------------------------------------------------------------------------------------
# Raw audit logging: <run_dir>/logs/run.log (every state transition + HTTP request) and logs/<stage>.log (every command,
# its raw stdout/stderr, exit code, duration, termination reason). Size-capped with rotation; secrets are redacted.
# --------------------------------------------------------------------------------------------------------------------
LOG_STAGE_CAP = 5 * 1024 * 1024
LOG_RUN_CAP = 20 * 1024 * 1024
LOG_COMMAND_CAP = 4 * 1024 * 1024  # raw output kept in a stage log per single command; the rest is counted, not stored
_LOG_LOCK = threading.Lock()
_SECRETS = (
    (re.compile(r"(?i)(authorization[\"']?\s*[:=]\s*[\"']?(?:bearer|basic|token)?\s*)[^\s\"',;]+"), r"\1[redacted]"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 [redacted]"),
    (re.compile(r"(?i)((?:api[_-]?key|apikey|x-api-key|access[_-]?token|auth[_-]?token|token|secret|passw(?:or)?d|client[_-]?secret)[\"']?\s*[=:]\s*[\"']?)[^\s\"'&,;]+"), r"\1[redacted]"),
    (re.compile(r"(?i)(\s--?(?:api-?key|key|token|secret|password|pass|auth)\s+)[^\s]+"), r"\1[redacted]"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{30,}\b|\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), "[redacted]"),
)


_SECRET_FLAG = re.compile(r"(?i)^--?(?:api-?key|key|token|secret|password|pass|auth|authorization|header|h)$")


def redact_argv(args: list) -> list:
    """argv for the audit log: secret-looking values (the token after --api-key, `Authorization: ...`, key=value) are masked."""
    out, hide = [], False
    for arg in map(str, args):
        out.append("[redacted]" if hide and not arg.startswith("-") and re.search(r"(?i)token|key|secret|pass|auth|bearer|[A-Za-z0-9]{24,}", arg) else redact_text(arg))
        hide = bool(_SECRET_FLAG.match(arg))
    return out


def redact_text(text: str) -> str:
    for pattern, replacement in _SECRETS:
        text = pattern.sub(replacement, text)
    return text


def run_log_path(state_path: str | Path, stage: str | None = None) -> Path:
    """logs/run.log (stage None/'run') or logs/<stage>.log of a run."""
    name = stage or "run"
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name):
        raise ValueError("invalid log name")
    return _run_dir(Path(state_path)) / "logs" / f"{name}.log"


def _rotate(path: Path, keep: int) -> None:
    for index in range(keep, 0, -1):
        source = path if index == 1 else path.with_name(f"{path.name}.{index - 1}")
        if source.exists():
            os.replace(source, path.with_name(f"{path.name}.{index}"))


class _Log:
    """Append-only text log with size-based rotation. Never raises: auditing must not be able to fail a scan."""

    def __init__(self, path: Path, cap: int, keep: int = 2):
        self.path, self.cap, self.keep, self.handle, self.size = path, cap, keep, None, 0

    def write(self, text: str) -> None:
        with _LOG_LOCK:
            try:
                if self.handle is None:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    self.handle = self.path.open("a", encoding="utf-8", errors="replace")
                    self.size = self.path.stat().st_size
                if self.size and self.size + len(text) > self.cap:
                    self.handle.close()
                    _rotate(self.path, self.keep)
                    self.handle, self.size = self.path.open("a", encoding="utf-8", errors="replace"), 0
                self.handle.write(text)
                self.handle.flush()
                self.size += len(text)
            except OSError:
                self.handle = None

    def close(self) -> None:
        with _LOG_LOCK:
            if self.handle:
                with contextlib.suppress(OSError):
                    self.handle.close()
                self.handle = None


def append_log(path: Path, text: str, *, cap: int = LOG_RUN_CAP, keep: int = 3) -> None:
    log = _Log(path, cap, keep)
    log.write(text)
    log.close()


def tail_log(path: str | Path, offset: int | None = None, limit: int = 65536) -> tuple[str, int, int]:
    """(chunk, next_offset, size). offset None/negative = the last `limit` bytes; an offset past the end means the file
    rotated, so reading restarts at 0. Poll with next_offset to follow a live log."""
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError:
        return "", 0, 0
    limit = max(1, min(int(limit), 1024 * 1024))
    if offset is None or offset < 0:
        offset = max(0, size - limit)
    elif offset > size:
        offset = 0
    with path.open("rb") as handle:
        handle.seek(offset)
        data = handle.read(limit)
    return data.decode("utf-8", "replace"), offset + len(data), size


_PENDING = threading.local()


def log_event(state: dict, stage: str, status: str, message: str, actor: str | None = None) -> None:
    """Append to the capped live activity feed of the state AND queue the line for the uncapped run.log."""
    at = _utcnow()
    state.setdefault("activity", []).append({"at": at, "stage": stage, "status": status, "message": message, **({"actor": actor} if actor else {})})
    state["activity"] = state["activity"][-100:]
    if not hasattr(_PENDING, "lines"):
        _PENDING.lines = []
    _PENDING.lines.append(f"{at} {stage} {status}{f' by {actor}' if actor else ''}: {redact_text(message)}\n")


def _flush_events(state_path: Path) -> None:
    lines, _PENDING.lines = getattr(_PENDING, "lines", []), []
    if lines:
        append_log(run_log_path(state_path), "".join(lines))


# Which run this process is executing, so HTTP helpers that only get a URL can log and honour kill/pause.
_RUN_CTX: dict = {"state_path": None}
_TERMINATED = threading.Event()  # set by the SIGTERM handler of a run_job child: the control plane wants this process gone


def set_run_context(state_path: str | Path | None) -> None:
    _RUN_CTX["state_path"] = Path(state_path) if state_path else None


def install_term_handler() -> None:
    """run_job only: turn SIGTERM into a cooperative stop so `finally` blocks still reap every tool child."""
    signal.signal(signal.SIGTERM, lambda *_: _TERMINATED.set())


_STOP_CACHE: dict = {}


def _stop_kind(path: Path) -> str | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (stat.st_mtime_ns, stat.st_ino, stat.st_size)  # state writes are atomic renames: any change moves one of these
    hit = _STOP_CACHE.get(path)
    if hit and hit[0] == key:
        return hit[1]
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    kind = "kill" if state.get("kill_requested") or state.get("status") == "killed" else "pause" if state.get("pause_requested") else None
    _STOP_CACHE[path] = (key, kind)
    return kind


def check_stop(state_path: str | Path | None = None) -> None:
    """Raise OperatorStop when the run was killed/paused (or this process got SIGTERM). Cheap: call it between requests."""
    if _TERMINATED.is_set():
        raise OperatorStop("kill", "terminated by signal")
    path = Path(state_path) if state_path else _RUN_CTX["state_path"]
    if path is not None and (kind := _stop_kind(path)):
        raise OperatorStop(kind)


def interruptible_sleep(seconds: float, state_path: str | Path | None = None) -> None:
    """time.sleep that notices kill/pause within a second."""
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        check_stop(state_path)
        time.sleep(min(left, 1.0))
    check_stop(state_path)


def http_log(method: str, url: str, status, size: int, started: float) -> None:
    path = _RUN_CTX["state_path"]
    if path is not None:
        append_log(run_log_path(path), f"{_utcnow()} http {method} {redact_text(url)} -> {status} {size}B {int((time.monotonic() - started) * 1000)}ms\n")


# --------------------------------------------------------------------------------------------------------------------
# Process identity & termination (pid reuse safe: a recorded child is only signalled when /proc start time still matches)
# --------------------------------------------------------------------------------------------------------------------
def _proc_stat(pid) -> tuple[str, int] | None:
    """(state letter, start time in clock ticks since boot) of a live pid, else None."""
    try:
        raw = Path(f"/proc/{int(pid)}/stat").read_text()
        fields = raw[raw.rindex(")") + 2:].split()
        return fields[0], int(fields[19])
    except (OSError, ValueError, IndexError, TypeError):
        return None


def _proc_start(pid) -> int | None:
    stat = _proc_stat(pid)
    return stat[1] if stat else None


def _proc_alive(pid) -> bool:
    stat = _proc_stat(pid)
    return bool(stat) and stat[0] not in {"Z", "X"}


def _boot_time() -> float:
    try:
        for line in Path("/proc/stat").read_text().splitlines():
            if line.startswith("btime "):
                return float(line.split()[1])
    except (OSError, ValueError):
        pass
    return 0.0


def lease_alive(lease) -> bool:
    """True only while the lease's owner is still that same process on this host (pid reuse cannot fake it)."""
    lease = lease or {}
    if not lease or lease.get("host") != socket.gethostname() or not _proc_alive(lease.get("pid")):
        return False
    if lease.get("pid_start") is not None:
        return _proc_start(lease["pid"]) == lease["pid_start"]
    try:
        taken = datetime.fromisoformat(lease["started_at"].replace("Z", "+00:00")).timestamp()
    except (KeyError, AttributeError, ValueError):
        return True
    return _boot_time() + _proc_start(lease["pid"]) / os.sysconf("SC_CLK_TCK") <= taken + 5  # a process born after the lease cannot own it


def _child_alive(child: dict, unit_running: bool) -> bool:
    stat = _proc_stat(child.get("pid"))
    if not stat or stat[0] in {"Z", "X"}:
        return False
    return stat[1] == child["start"] if child.get("start") is not None else unit_running  # legacy record without a start time


def _tagged_pids(run_id: str) -> list[int]:
    """Every process whose initial environment carries BB_RUN_ID=<run_id>: tools and all their descendants, however they daemonised."""
    needle, me, found = f"\0BB_RUN_ID={run_id}\0".encode(), os.getpid(), []
    try:
        entries = [entry for entry in os.listdir("/proc") if entry.isdigit() and int(entry) != me]
    except OSError:
        return found
    for entry in entries:
        try:
            if needle in b"\0" + Path(f"/proc/{entry}/environ").read_bytes() + b"\0":
                found.append(int(entry))
        except OSError:
            continue
    return found


def terminate_run_processes(state: dict, *, grace: float = 3.0, executor: bool = True) -> int:
    """SIGTERM, then SIGKILL after `grace`, every process of the run: recorded children (process groups), the run's tagged
    descendants and (host-local, identity verified) the executor. Safe to call repeatedly. Returns how many pids were signalled."""
    me, my_group = os.getpid(), os.getpgrp()
    pids: set[int] = set()
    groups: set[int] = set()
    for detail in state.get("stages", {}).values():
        for unit in detail.get("units", []):
            kids = unit.get("children") or ([{"pid": unit["pid"], "pgid": unit.get("pgid")}] if unit.get("pid") else [])
            for kid in kids:
                if kid.get("pid") and kid["pid"] != me and _child_alive(kid, unit.get("status") == "running"):
                    pids.add(kid["pid"])
                    if kid.get("pgid") and kid["pgid"] != my_group:
                        groups.add(kid["pgid"])
    lease = state.get("lease_owner") or {}
    if executor and lease.get("pid") not in (None, me) and lease_alive(lease):
        pids.add(lease["pid"])
    pids |= set(_tagged_pids(state["run_id"]))

    def send(signum, only_alive=False):
        for group in groups:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(group, signum)
        for pid in pids:
            if not only_alive or _proc_alive(pid):
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.kill(pid, signum)

    if not pids and not groups:
        return 0
    send(signal.SIGTERM)
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and any(_proc_alive(pid) for pid in pids):
        time.sleep(0.05)
    send(signal.SIGKILL)  # groups always (stragglers the leader left behind), pids only if still there
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline and any(_proc_alive(pid) for pid in pids):
        time.sleep(0.05)
    return len(pids)


def _clear_processes(unit: dict) -> None:
    for key in ("pid", "pgid", "children"):
        unit.pop(key, None)


def mutate_state(state_path: str | Path, mutation: Callable[[dict], None], *, revive: bool = False) -> dict:
    """Atomically load -> mutate -> save the manifest under the state lock.

    Stop wins: a kill (or a parked pause) that was in the file before this mutation is never overwritten by it, so an
    executor finishing a unit cannot resurrect a killed run. Only an explicit resume passes revive=True.
    """
    path = Path(state_path)
    _PENDING.lines = []
    try:
        with _lock(_state_lock_path(path)):
            state = load_state(path)
            killed = not revive and (state.get("kill_requested") or state["status"] == "killed")
            parked = not revive and state["status"] == "paused" and state.get("pause_requested")
            mutation(state)
            if killed:
                state["status"], state["kill_requested"] = "killed", True
            elif parked and state["status"] == "running":
                state["status"] = "paused"
            state["state_seq"] += 1
            state["updated_at"] = _utcnow()
            _atomic_write(path, _json(state) + "\n")
        _flush_events(path)
        return state
    finally:
        _PENDING.lines = []


def control_run(state_path: str | Path, action: str, stage: str | None = None, *, single_stage: bool = False, actor: str = "operator") -> dict:
    """Apply a pipeline control to the durable manifest, then make it true in the process table.

    run/skip: arm one stage. pause/stop: park after interrupting the current tool (immediately when nothing runs).
    kill: terminal; SIGTERM->SIGKILL of every child and the executor, safe to repeat. resume: pending/paused/waiting/blocked,
    a pause not yet honoured, or a killed run, goes back to pending.
    """
    if action not in {"run", "skip", "stop", "pause", "kill", "resume"}:
        raise ValueError("invalid pipeline action")
    path = Path(state_path)

    def change(state):
        if state.get("lease_owner") and not lease_alive(state["lease_owner"]):
            state["lease_owner"] = None  # a crashed executor must not make the run look busy forever
        message = None
        if action in {"run", "skip"}:
            if state["status"] not in {"waiting_input", "paused", "pending"} or state.get("lease_owner"):
                raise ValueError("stop the pipeline before changing a stage")
            if single_stage and state.get("target_stage") and not state.get("pause_requested") and not (state["status"] == "waiting_input" and stage == state["target_stage"]):
                raise ValueError("a stage is already queued")
            next_stage = next((name for name in state.get("stage_order", STAGES)
                               if state["stages"][name]["status"] not in TERMINAL_STAGE_STATES), None)
            if not stage or stage not in state["stages"] or state["stages"][stage]["status"] not in {"pending", "blocked_upstream"} or (not single_stage and stage != next_stage):
                raise ValueError("only a pending stage can be run or skipped")
            if action == "run" and stage in STAGES and not single_stage:
                raise ValueError("registered stages run through the executor")
            if action == "skip" and stage in OUTPUT_FILES:
                output = _run_dir(path, state) / OUTPUT_FILES[stage]
                if not output.exists():
                    _atomic_write(output, "")
            if action == "run" and stage in STAGES:
                state["target_stage"] = stage
                state["status"] = "pending"
                state["pause_requested"] = False
                state["kill_requested"] = False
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
            message = f"{action.title()} {stage}"
        elif action in {"stop", "pause"}:
            if state["status"] in {"completed", "completed_with_errors", "failed", "killed"}:
                raise ValueError("pipeline is already terminal")
            state["pause_requested"] = True
            if not state.get("lease_owner"):
                state["status"] = "paused"
            message = "Pause requested: the current tool is interrupted and the unit goes back to pending"
        elif action == "kill":
            if state["status"] in {"completed", "completed_with_errors", "failed"}:
                raise ValueError("pipeline is already terminal")
            state["kill_requested"] = True
            state["status"] = "killed"
            state["completed_at"] = state.get("completed_at") or _utcnow()
            message = "Kill requested"
        else:
            if state["status"] == "running" and state.get("pause_requested") and state.get("lease_owner"):
                state["pause_requested"] = False  # the executor has not parked yet: just let it carry on
                log_event(state, stage or "pipeline", "running", "Resume requested (pause withdrawn)", actor)
                return
            if state["status"] not in {"paused", "waiting_input", "waiting_rate_limit", "blocked_drift", "blocked_scope", "pending", "killed"} and not (state["status"] == "running" and not state.get("lease_owner")):
                raise ValueError("pipeline is not resumable in its current state")  # (running with no live lease = a crashed executor: resumable)
            state["pause_requested"] = False
            state["kill_requested"] = False
            state["crash_count"] = 0  # a human pressing Run starts the crash budget afresh
            if state["status"] == "killed":
                state["completed_at"] = None
            state["status"] = "pending"
            if single_stage:
                if not stage or stage not in state["stages"] or state["stages"][stage]["status"] in TERMINAL_STAGE_STATES:
                    raise ValueError("only an unfinished stage can be resumed")
                state["target_stage"] = stage
            else:
                state["target_stage"] = None
            message = "Resume requested"
        log_event(state, stage or "pipeline", state["status"], message, actor)

    updated = mutate_state(path, change, revive=action in {"resume", "run"})
    if action == "kill":
        terminate_run_processes(updated)

        def settle(state):
            state["lease_owner"] = None
            state["crash_count"] = 0
            for detail in state.get("stages", {}).values():
                for unit in detail.get("units", []):
                    if unit.get("status") == "running":  # the tool died with the run, not because of the unit: no attempt consumed
                        unit.update(status="pending", attempt=max(0, unit.get("attempt", 1) - 1))
                    _clear_processes(unit)

        try:
            updated = mutate_state(path, settle)
        except (PipelineError, OSError):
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
        raise ValueError("recon stages must appear in their registered (dependency) order")
    # A requirement left out of the workflow is not an error (phase/tool runs): the executor seeds it from the latest finished
    # run of this target or blocks the stage as blocked_upstream. A requirement placed AFTER its consumer always is one.
    for name in recon_names:
        late = [req for req in STAGE_REQUIRES.get(name, ()) if req in names and names.index(req) > names.index(name)]
        if late:
            raise ValueError(f"{name} needs {', '.join(late)} to run before it")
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
                if default_workflow or {item["name"] for item in existing.get("workflow", legacy)} == set(names):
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
            "crash_count": 0,  # consecutive executor crashes with no unit committed in between (worker.reap)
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
    if status == "blocked_upstream":
        return "Blocked"
    return "Pending"


_FP_CACHE: dict = {}


def _binary_fingerprint(name: str) -> dict:
    path = _binary(name)
    if not path:
        return {"name": name, "path": None, "version": "missing"}
    stat = Path(path).stat()
    key = (name, path, stat.st_mtime_ns, stat.st_size)
    if key not in _FP_CACHE:  # `tool -version` costs a process start (up to 5 s): once per binary, not once per stage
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
        _FP_CACHE[key] = {"name": name, "path": path, "version": version, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
    return dict(_FP_CACHE[key])


def _fingerprint_for_log(path: str) -> str:
    """Binary identity for the audit log without ever executing it: cached version if known, else size/mtime."""
    try:
        stat = Path(path).stat()
    except OSError:
        return f"{path} (not found)"
    known = next((value for key, value in _FP_CACHE.items() if key[1] == path and key[2:] == (stat.st_mtime_ns, stat.st_size)), None)
    return f"{path} version={known['version']!r} size={stat.st_size} mtime_ns={stat.st_mtime_ns}" if known else f"{path} size={stat.st_size} mtime_ns={stat.st_mtime_ns}"


def _record_process(state_path: Path, stage: str, seq: int, process: subprocess.Popen):
    try:
        pgid = os.getpgid(process.pid)
    except ProcessLookupError:  # already exited: nothing left to signal, nothing to record
        return
    child = {"pid": process.pid, "pgid": pgid, "start": _proc_start(process.pid), "argv0": Path(str(process.args[0])).name, "at": _utcnow()}

    def update(state):
        unit = next((item for item in state["stages"].get(stage, {}).get("units", []) if item["seq"] == seq), None)
        if unit is None:
            return
        unit.setdefault("children", []).append(child)
        unit["pid"], unit["pgid"] = child["pid"], child["pgid"]
        unit["lease_generation"] = (state.get("lease_owner") or {}).get("generation", 0)

    mutate_state(state_path, update)


def _forget_process(state_path: Path, stage: str, seq: int, pid: int) -> None:
    def update(state):
        unit = next((item for item in state["stages"].get(stage, {}).get("units", []) if item["seq"] == seq), None)
        if unit is None:
            return
        left = [kid for kid in unit.get("children", []) if kid["pid"] != pid]
        if left:
            unit["children"], unit["pid"], unit["pgid"] = left, left[-1]["pid"], left[-1]["pgid"]
        else:
            _clear_processes(unit)

    try:
        mutate_state(state_path, update)
    except (PipelineError, OSError):  # state file gone/odd: the process is dead anyway
        pass


def _reap_process(process: subprocess.Popen, grace: float) -> None:
    """Whole process group: SIGTERM, wait `grace`, SIGKILL. Never waits forever (a tool in uninterruptible I/O is abandoned)."""
    group = process.pid
    if process.poll() is None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(group, signal.SIGTERM)
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=grace)
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(group, signal.SIGKILL)  # the leader is gone or ignored TERM; nothing it spawned may outlive the unit
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=5)


def _run_command_inner(state_path: Path, stage: str, unit: dict, args: list[str], *, input_text: str | None = None, timeout: int = 600, cwd: Path | None = None, env: dict | None = None) -> list[str]:
    state_path = Path(state_path)
    if not args[0]:
        raise UnitFailure(f"{Path(args[0] or 'tool').name} is not installed")
    check_stop(state_path)
    name = Path(args[0]).name
    child_env = {**os.environ, **(env or {}), "BB_RUN_ID": state_path.stem}  # BB_RUN_ID lets kill find every descendant
    log = _Log(run_log_path(state_path, stage if re.fullmatch(r"[a-z][a-z0-9_]{0,39}", stage or "") else None), LOG_STAGE_CAP)
    started = time.monotonic()
    log.write(f"==== {_utcnow()} unit={unit.get('id', unit.get('seq'))} attempt={unit.get('attempt')} timeout={timeout}s\n"
              f"argv: {json.dumps(redact_argv(args))}\ncwd: {cwd or os.getcwd()}\nbinary: {_fingerprint_for_log(args[0])}\n"
              f"env_keys: {','.join(sorted(child_env))}\n")
    try:
        process = subprocess.Popen(
            args,
            stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            start_new_session=True,
            cwd=cwd,
            env=child_env,
        )
    except OSError as exc:
        log.write(f"---- spawn failed: {exc}\n")
        log.close()
        raise UnitFailure(f"cannot start {args[0]}: {exc}") from exc
    out: list[str] = []
    err: list[str] = []

    def pump(stream, tag, sink):
        total = 0
        for line in stream:
            sink.append(line)
            total += len(line)
            if total <= LOG_COMMAND_CAP:
                log.write(f"{tag}| {redact_text(line[:8192])}" + ("" if line.endswith("\n") else "\n"))
            elif total - len(line) <= LOG_COMMAND_CAP:
                log.write(f"{tag}| [raw log truncated at {LOG_COMMAND_CAP} bytes; the stage still received all output]\n")

    def feed():
        try:
            process.stdin.write(input_text)
        except OSError:
            pass
        finally:
            with contextlib.suppress(OSError):
                process.stdin.close()

    threads = [threading.Thread(target=pump, args=(process.stdout, "O", out), daemon=True),
               threading.Thread(target=pump, args=(process.stderr, "E", err), daemon=True)]
    if input_text is not None:
        threads.append(threading.Thread(target=feed, daemon=True))
    for thread in threads:
        thread.start()
    reason = "ok"
    try:
        _record_process(state_path, stage, unit["seq"], process)
        deadline = time.monotonic() + timeout
        while process.poll() is None:
            check_stop(state_path)
            if time.monotonic() > deadline:
                reason = "timeout"
                break
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=0.25)
    except OperatorStop as stop:
        reason = {"kill": "killed", "pause": "paused"}.get(stop.kind, stop.kind)
        raise
    except BaseException:
        reason = "error"
        raise
    finally:
        _reap_process(process, grace=2 if reason == "killed" else 5)
        for thread in threads:
            thread.join(5)
        _forget_process(state_path, stage, unit["seq"], process.pid)
        if reason == "ok" and process.returncode and (kind := _stop_kind(state_path)):  # control SIGTERMed the tree before our poll noticed
            reason = {"kill": "killed", "pause": "paused"}[kind]
        log.write(f"---- exit={process.returncode} duration={time.monotonic() - started:.1f}s reason={reason} stdout={sum(map(len, out))}B stderr={sum(map(len, err))}B\n")
        log.close()

    if reason == "timeout":
        raise UnitFailure(f"{name} timed out after {timeout}s", retryable=(unit.get("attempt") or 1) <= 1, retry_after=60)
    if process.returncode:
        check_stop(state_path)  # the tool died because the operator killed/paused the run (control SIGTERMs the tree): not a unit failure
        message = "".join(err).strip()[-1000:] or f"exit {process.returncode}"
        retryable = process.returncode in {28, 75} or "429" in message or "rate limit" in message.lower()
        raise UnitFailure(message, retryable=retryable, retry_after=60 if retryable else 0)
    return [line.strip() for line in "".join(out).splitlines() if line.strip()]


# Tools that eat CPU/RAM/disk (Chromium for screenshots, big crawls, brute force, template engines). Only a couple may
# run at once across ALL pipelines and programs, so starting ten programs never means ten Chromiums.
_HEAVY_TOOLS = {"amass", "nuclei", "katana", "naabu", "dirb", "arjun", "theharvester", "fuzzhttpbypass", "fuzzhttpbypass.py", "ffuf", "puredns", "dalfox", "git-dumper", "cloud_enum", "gospider", "hakrawler"}


def _is_heavy(args: list[str]) -> bool:
    name = Path(args[0] or "").name.lower()
    return name in _HEAVY_TOOLS or (name == "httpx" and "-ss" in args)


@contextlib.contextmanager
def _heavy_slot(args: list[str], state_path: Path | None = None):
    """Cross-process semaphore (flock on N files). Waits for machine headroom first, then for a free slot.

    Both waits honour kill/pause (OperatorStop) when `state_path` is given, so a run parked behind a busy slot can always be stopped.
    """
    from ..resources import INSTANCE, heavy_slots, wait_for_headroom

    slots = heavy_slots()
    if not slots or not _is_heavy(args):
        yield
        return
    wait_for_headroom(stop=lambda: check_stop(state_path))
    directory = Path(os.environ.get("BB_SLOTS_DIR", INSTANCE / "slots"))
    directory.mkdir(parents=True, exist_ok=True)
    handle = None
    while handle is None:
        check_stop(state_path)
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
            time.sleep(1)
    try:
        yield
    finally:
        fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()


def _run_command(state_path: Path, stage: str, unit: dict, args: list[str], **kwargs) -> list[str]:
    """The one subprocess entry point of the pipeline: slot-aware, stop-aware, raw-logged, process-group killed."""
    with _heavy_slot(args, state_path):
        return _run_command_inner(state_path, stage, unit, args, **kwargs)


def _http_text(url: str, *, headers: dict | None = None, timeout: int = 30) -> str:
    check_stop()
    started = time.monotonic()
    try:
        with urlopen(Request(url, headers={"User-Agent": "bb-huge-recon/1", **(headers or {})}), timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
            http_log("GET", url, getattr(response, "status", 200), len(body), started)
            return body
    except HTTPError as exc:
        http_log("GET", url, exc.code, 0, started)
        retry = int(exc.headers.get("Retry-After", "60")) if exc.code in {429, 503} else 0
        raise UnitFailure(f"HTTP {exc.code} for {url}", retryable=bool(retry), retry_after=retry) from exc
    except URLError as exc:
        http_log("GET", url, f"error {exc.reason}", 0, started)
        raise UnitFailure(f"fetch failed for {url}: {exc.reason}", retryable=True, retry_after=60) from exc
    except OSError as exc:  # a server that accepts then stalls/resets raises TimeoutError from read(), not URLError
        http_log("GET", url, f"error {exc}", 0, started)
        raise UnitFailure(f"fetch failed for {url}: {exc}", retryable=True, retry_after=30) from exc


def _redact(value: str) -> str:
    if len(value) <= 8:
        return "*" * len(value)
    return value[:4] + "*" * min(16, len(value) - 8) + value[-4:]
