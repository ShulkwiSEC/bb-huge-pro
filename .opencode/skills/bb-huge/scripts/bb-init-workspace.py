#!/usr/bin/env python3
"""
bb-init-workspace.py — scaffold the hand-written files for a program workspace.

The bb-huge portal already auto-creates the workspace directory directly at
PROGRAMS_ROOT/<workspace_slug>/ (never nested under a "workspaces/" folder) the
moment bb_create_program / POST /api/v1/programs runs — see
app/workspaces.py::ensure_program_workspace. That call writes the *managed*
files: either legacy `CLAUDE.md` or (for v2 workspaces) `CONTEXT.md`, thin
`CLAUDE.md`/`AGENTS.md`, a Copilot `COPILOT.md` bootstrap,
`.agent-context-manifest.json`, shared `agent-modules`,
`PROGRESS.md` and harness/data symlinks. Never recreate
or move those by hand.

This script adds the *hand-written* layer that the portal does not generate:
CLAUDE.local.md, README.md,
Scope.txt, Out-of-Scope.txt, Policy.txt, Rewards.txt, scope.yaml, notes.md, and recon/findings/reports/ — matching the
layout of every existing program workspace (e.g. programs/nournet/). It is
idempotent: existing hand-written files are left untouched unless --force is
passed.

`--all-workspaces` additively installs/refreshes the managed Copilot bootstrap
and provider-awareness blocks in every initialized workspace without changing
program scope or migrating its context architecture.

Usage:
    python bb-init-workspace.py <program_id>
    python bb-init-workspace.py <program_id> --force
    python bb-init-workspace.py <program_id> \
        --scope-file scope.txt --out-of-scope-file oos.txt \
        --policy-file policy.txt --rewards-file rewards.txt

    python bb-init-workspace.py --workspace programs/example --check
    python bb-init-workspace.py <program_id> --migrate-context
    python bb-init-workspace.py --selftest

`--check` is read-only and validates an already migrated/new v2 workspace.
`--migrate-context` explicitly upgrades a legacy workspace; existing workspaces are
never migrated merely because the general harness was updated.

Each --*-file flag points at a plain text file whose contents are copied
verbatim (e.g. text pulled from bugbounty.sa/h1-brain by the calling agent).
Omit a flag to fall back to a default derived from the portal record.

Env: BB_HUGE_URL (default http://127.0.0.1:5500), DEV_KEY, PROGRAMS_ROOT
(default <repo_root>/programs).
"""

import argparse
import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from _bbenv import load_env  # noqa: E402

load_env()  # auto-load DEV_KEY/BB_HUGE_URL from the project-root .env
BASE_URL = os.environ.get("BB_HUGE_URL", "http://127.0.0.1:5500")
DEV_KEY = os.environ.get("DEV_KEY", "bb-huge-dev-key-change-me")
WORK_STATE_START = "<!-- bb-huge:current-work:start -->"
WORK_STATE_END = "<!-- bb-huge:current-work:end -->"
WORK_STATE_BLOCK = f"""{WORK_STATE_START}
## Current work and bounded context
Read and update `PROGRESS.md` as the one compact execution state. Keep only the current goal,
completed work, decisions, open questions, blockers, next action, and critical references. Before a
focused delegated task, retrieve only relevant Portal/Memory excerpts and assemble them with
`./bb-context assemble --task "<exact action>" --token-budget <N> --source <kind:ref=file>`.
Workers return evidence references to the lead; Portal claims remain authoritative.
{WORK_STATE_END}"""
SCRIPT_LIBRARY_START = "<!-- bb-huge:script-library:start -->"
SCRIPT_LIBRARY_END = "<!-- bb-huge:script-library:end -->"
SCRIPT_LIBRARY_BLOCK = f"""{SCRIPT_LIBRARY_START}
## Shared Script Library
Load the active provider's `script-library` skill. Find existing methods before
writing a new one:

```bash
bb script retrieve <technology>
bb script query <vulnerability>
bb graph retrieve-method "<need>"
```

Open the cited method README and verify required context and side effects before
execution. After actually trying a method, record one safe feedback signal with
`bb script rate <method> --like|--dislike --reason "<why>"`; check accumulated
feedback with `bb script score <method>`. Never put secrets, PII, tokens, or raw
target data in feedback.
{SCRIPT_LIBRARY_END}"""
RECON_NAV_START = "<!-- bb-huge:recon-navigation:start -->"
RECON_NAV_END = "<!-- bb-huge:recon-navigation:end -->"
RECON_NAV_BLOCK = f"""{RECON_NAV_START}
## Recon workspace navigation
Query `recon/{{discovery,liveness,historical,js_miner,misconfigs}}/*.jsonl` with
grep/rg/jq/head/tail — never bulk-read a `.jsonl` file into context. Check
`recommended_next_actions` from `bb_get_program_brief` (mirrored to
`recon/NEXT_ACTIONS.generated.md`, cat-able with no MCP round-trip) before guessing a
next step — it is already gated against this program's prohibited testing methods.
Full navigation table, query one-liners, target prioritization (live fingerprinted
hosts and Smart-Tip matches over generic subdomain lists), and 403/429 handling: your
harness's `skills/bb-huge/references/bb-recon.md` ("Agent Workspace Navigation").
{RECON_NAV_END}"""
SPECIALIST_PIPELINE_START = "<!-- bb-huge:specialist-pipeline:start -->"
SPECIALIST_PIPELINE_END = "<!-- bb-huge:specialist-pipeline:end -->"
SPECIALIST_PIPELINE_BLOCK = f"""{SPECIALIST_PIPELINE_START}
## Evaluation and reporting pipeline
- The lead owns claims, routing, Current Work State, review, and operator gates. Handoffs
  contain compact portal IDs, immutable evidence references, current fingerprints,
  and exact scope constraints—not broad credentials or pasted histories.
- Route finding lifecycle assessment to `vulnerability-evaluator` as the Triage
  Specialist. It prepares evidence-profile inputs and invokes
  `bb_evaluate_vulnerability`; the portal's `vuln-eval-2` result alone owns the
  decision, severity, reason codes, and lifecycle state.
- Dispatch `report-writer` only for a current, non-stale `TRIAGED` evaluation and
  its exact draft. It formats the platform report or narrates the authoritative
  `bb_get_executive_report` snapshot without recalculating or overriding technical
  state. Stale or missing proof returns to the lead/Triage Specialist.
- Triage and writing are sequential for one finding. At most three independent,
  already-claimed findings may run in parallel. The lead refetches portal state and
  verifies returned IDs before accepting a handoff. External submission and
  follow-up remain operator-only.
{SPECIALIST_PIPELINE_END}"""

AGENT_CONTEXT_VERSION = "3.0"
AGENT_CONTEXT_MANIFEST = ".agent-context-manifest.json"
AGENT_BOOTSTRAP_MARKER = "<!-- bb-huge:managed-agent-bootstrap -->"
LEGACY_AGENT_BOOTSTRAP_MARKER = "<!-- bb-huge:copilot-compatible-legacy-agent-bootstrap -->"
COPILOT_WORKSPACE_START = "<!-- bb-huge:copilot-workspace:start -->"
COPILOT_WORKSPACE_END = "<!-- bb-huge:copilot-workspace:end -->"
COPILOT_PROVIDER_START = "<!-- bb-huge:copilot-provider:start -->"
COPILOT_PROVIDER_END = "<!-- bb-huge:copilot-provider:end -->"
COPILOT_PROVIDER_BLOCK = f"""{COPILOT_PROVIDER_START}
## GitHub Copilot CLI
Copilot uses the native instructions, MCP configuration, hooks, and specialist
profiles linked under `.github/`. Read this workspace's `COPILOT.md` bootstrap
before work; it directs to the authoritative `CONTEXT.md` or legacy `CLAUDE.md`
and exact scope. Attribute Copilot-authored Portal mutations as `copilot`.
Claude, Codex, OpenCode, and Copilot share the same program scope and operator
gates; always use the actual provider identity.
{COPILOT_PROVIDER_END}"""
REQUIRED_CONTEXT_MODULES = (
    "HUNTING_CORE.md", "MEMORY.md", "PORTAL.md", "RECON.md",
    "CONTINUITY.md", "REPORTING.md", "SWARM.md",
)


def context_source_dir() -> Path:
    # The script is copied into .codex/.opencode by the harness generators.
    # Workspace `agent-modules` must still point at the single hand-authored
    # canonical source under .claude, otherwise the next portal refresh would
    # see a different symlink target. Build the name dynamically so provider
    # sync path-rewriting cannot rewrite this canonical-source decision.
    repo_root = Path(__file__).resolve().parents[4]
    canonical = repo_root / ("." + "claude") / "skills" / "bb-huge" / "context"
    if canonical.is_dir():
        return canonical
    return Path(__file__).resolve().parents[1] / "context"


def agent_bootstrap() -> str:
    return f"""{AGENT_BOOTSTRAP_MARKER}
# Agent bootstrap gate
Before hunting, target-network, recon, portal mutation, or reporting work, read and follow `./CONTEXT.md` in full.
`CONTEXT.md` is the canonical program execution context; this file is only a provider bootstrap.
Copilot sessions also read `./COPILOT.md` for their provider-specific bootstrap.
Load `agent-modules/*.md` only when `CONTEXT.md` says the corresponding trigger has fired.
Use the actual runtime provider identity (`claude`, `codex`, `opencode`, or `copilot`) for provider-authored portal mutations.

{COPILOT_PROVIDER_BLOCK}
"""


def legacy_agent_bootstrap() -> str:
    return f"""{LEGACY_AGENT_BOOTSTRAP_MARKER}
# Program workspace provider bootstrap
Before bounty work, read `COPILOT.md` when using Copilot, then read `CONTEXT.md`
if present or otherwise read `CLAUDE.md` and `scope.yaml` for the authoritative
program authorization and scope. Use the actual provider identity for Portal
mutations. Provider configuration and named Copilot profiles are linked under
`.github/`; shared policy remains in the canonical bb-huge harness.

{COPILOT_PROVIDER_BLOCK}
"""


def render_copilot_md() -> str:
    repo_root = Path(__file__).resolve().parents[4]
    source = repo_root / ".claude" / "provider-contexts" / "copilot-workspace.md"
    if not source.is_file():
        raise RuntimeError(f"missing Copilot workspace bootstrap source: {source}")
    return source.read_text(encoding="utf-8")


def _read_context_source(name: str) -> str:
    path = context_source_dir() / name
    if not path.is_file():
        raise RuntimeError(f"missing bb-huge context source: {path}")
    return path.read_text(encoding="utf-8")


def render_context_md(p: dict) -> str:
    template = _read_context_source("CONTEXT.template.md")
    hunting_core = _read_context_source("HUNTING_CORE.md").strip()
    report_reference, report_sync = platform_report_guidance(p.get("platform"))
    replacements = {
        "{{PROGRAM_NAME}}": str(p["name"]),
        "{{PLATFORM}}": str(p.get("platform") or "unknown"),
        "{{PROGRAM_URL}}": str(p.get("program_url") or "not set"),
        "{{PORTAL_ID}}": str(p["id"]),
        "{{SLUG}}": str(p["workspace_slug"]),
        "{{FIELD}}": str(p.get("field") or "web"),
        "{{SCOPE_IN}}": str(p.get("scope_in") or "No scope has been recorded. Stop and ask the operator before testing."),
        "{{SCOPE_OUT}}": str(p.get("scope_out") or "No exclusions have been recorded; still follow platform policy and avoid destructive testing."),
        "{{PROGRAM_POLICY}}": str(p.get("notes") or "Read the local policy files before testing."),
        "{{REPORT_REFERENCE}}": report_reference,
        "{{REPORT_SYNC}}": report_sync,
        "{{HUNTING_CORE}}": hunting_core,
    }
    for token, value in replacements.items():
        template = template.replace(token, value)
    unresolved = __import__("re").findall(r"{{[A-Z0-9_]+}}", template)
    if unresolved:
        raise RuntimeError(f"unresolved context template tokens: {sorted(set(unresolved))}")
    return template.rstrip() + "\n"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_context_manifest(workspace: Path, p: dict) -> None:
    files = {}
    for rel in ("CONTEXT.md", "CLAUDE.md", "AGENTS.md", "COPILOT.md"):
        path = workspace / rel
        if path.is_file():
            files[rel] = _sha256(path)
    for name in REQUIRED_CONTEXT_MODULES:
        path = context_source_dir() / name
        if path.is_file():
            files[f"agent-modules/{name}"] = _sha256(path)
    manifest = {
        "schema": 1,
        "architecture": "bb-huge-program-context",
        "version": AGENT_CONTEXT_VERSION,
        "program_id": p["id"],
        "workspace_slug": p["workspace_slug"],
        "managed_by": "bb-init-workspace.py --migrate-context",
        "files": files,
    }
    temporary = workspace / ".agent-context-manifest.json.tmp"
    temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(workspace / AGENT_CONTEXT_MANIFEST)


def migrate_context(p: dict, workspace: Path) -> None:
    context_dir = context_source_dir()
    for name in ("CONTEXT.template.md",) + REQUIRED_CONTEXT_MODULES:
        _read_context_source(name)

    modules = workspace / "agent-modules"
    if modules.is_symlink():
        if modules.resolve() != context_dir.resolve():
            raise RuntimeError(f"{modules} points to the wrong target")
    elif modules.exists():
        raise RuntimeError(f"{modules} exists and is not a symlink; move it aside before migration")
    else:
        modules.symlink_to(Path(os.path.relpath(context_dir, workspace)), target_is_directory=True)

    for filename, content in (
        ("CONTEXT.md", render_context_md(p)),
        ("CLAUDE.md", "@CONTEXT.md\n"),
        ("AGENTS.md", agent_bootstrap()),
    ):
        temporary = workspace / f".{filename}.tmp"
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(workspace / filename)
    ensure_copilot_workspace(workspace)
    _write_context_manifest(workspace, p)


def check_workspace(workspace: Path) -> list[str]:
    """Return validation problems without mutating workspace or requiring portal metadata."""
    problems = []
    if not workspace.is_dir():
        return [f"workspace does not exist: {workspace}"]
    manifest_path = workspace / AGENT_CONTEXT_MANIFEST
    if not manifest_path.is_file():
        problems.append(f"missing {AGENT_CONTEXT_MANIFEST} (legacy/unmigrated workspace)")
        return problems
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"invalid {AGENT_CONTEXT_MANIFEST}: {exc}"]
    if manifest.get("architecture") != "bb-huge-program-context":
        problems.append("manifest architecture is not bb-huge-program-context")
    if str(manifest.get("version")) != AGENT_CONTEXT_VERSION:
        problems.append(f"manifest version {manifest.get('version')!r} != {AGENT_CONTEXT_VERSION!r}")

    modules = workspace / "agent-modules"
    if not modules.is_symlink():
        problems.append("agent-modules is missing or is not the shared context symlink")
    elif modules.resolve() != context_source_dir().resolve():
        problems.append(f"agent-modules points to {modules.resolve()}, expected {context_source_dir().resolve()}")

    claude = workspace / "CLAUDE.md"
    if not claude.is_file() or claude.read_text(encoding="utf-8") != "@CONTEXT.md\n":
        problems.append("CLAUDE.md is not the thin @CONTEXT.md bootstrap")
    agents = workspace / "AGENTS.md"
    if not agents.is_file() or AGENT_BOOTSTRAP_MARKER not in agents.read_text(encoding="utf-8", errors="replace"):
        problems.append("AGENTS.md is not the managed v2 bootstrap")
    copilot = workspace / "COPILOT.md"
    if not copilot.is_file() or COPILOT_WORKSPACE_START not in copilot.read_text(encoding="utf-8", errors="replace"):
        problems.append("COPILOT.md is missing its managed workspace bootstrap")
    context = workspace / "CONTEXT.md"
    if not context.is_file():
        problems.append("missing CONTEXT.md")

    expected = manifest.get("files") or {}
    if "COPILOT.md" not in expected:
        problems.append("manifest missing hash: COPILOT.md")
    for rel, digest in sorted(expected.items()):
        path = workspace / rel
        if not path.is_file():
            problems.append(f"missing manifest file: {rel}")
            continue
        actual = _sha256(path)
        if actual != digest:
            problems.append(f"hash drift: {rel}")
    for name in REQUIRED_CONTEXT_MODULES:
        rel = f"agent-modules/{name}"
        if rel not in expected:
            problems.append(f"manifest missing hash: {rel}")
    return problems


def api_get(path: str) -> dict:
    req = urllib.request.Request(
        f"{BASE_URL}/api/v1{path}", headers={"X-Dev-Key": DEV_KEY}
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())


def programs_root() -> Path:
    env = os.environ.get("PROGRAMS_ROOT")
    if env:
        return Path(env).resolve()
    # <harness>/skills/bb-huge/scripts/bb-init-workspace.py -> repo root is 4 up
    return Path(__file__).resolve().parents[4] / "programs"


def split_lines(text: str | None) -> list[str]:
    return [ln.strip() for ln in (text or "").splitlines() if ln.strip()]


def platform_report_guidance(platform: str | None) -> tuple[str, str]:
    """(report-reference line, submission/sync line) for the program's platform,
    so a non-bugbounty.sa workspace does not get bbsa-only instructions."""
    key = (platform or "").lower().replace(" ", "").replace("-", "")
    generic_sync = (
        "The submitted platform report is NOT auto-synced: when the portal finding "
        "differs from the submitted copy, prepare a fresh platform-format draft and "
        "flag the mismatch to the operator via `bb_ask_operator`. External submission "
        "always requires operator approval."
    )
    if key in {"bugbounty.sa", "bugbountysa"}:
        return (
            "Report format: Bugbounty.sa is Quill rich text, NOT Markdown — write "
            "Markdown and let the `bbsa` CLI convert. Read report-style-bugbountysa.txt "
            "and the worked model report-example-bugbountysa.md (in your harness "
            "references) before writing.",
            "The submitted/pushed platform report is NOT auto-synced: when the portal "
            "finding differs from the platform copy, regenerate a bbsa draft with "
            "`bbsa reports draft`; a pushed bbsa report is irreversible, so flag the "
            "mismatch to the operator via `bb_ask_operator`. Never push without "
            "operator approval.",
        )
    refs = {
        "hackerone": "report-style-hackerone.md (Markdown supported)",
        "bugcrowd": "report-style-bugcrowd.md (Markdown; VRT drives P1–P5 severity)",
        "intigriti": "the intigriti rule + intigriti-report-writing.md reference",
        "yeswehack": "report-style-yeswehack.md (plus the official ywh:write/ywh:triage/ywh:gotchas skills)",
    }
    ref = refs.get(key)
    if ref:
        return (
            f"Report format: read {ref} and the quality bar in "
            "report-example-bugbountysa.md (in your harness references) before writing.",
            generic_sync,
        )
    return (
        "Report format: use the reference matching this platform under your harness "
        "references (or the platform's official reporting docs if none exists), and the "
        "quality bar in report-example-bugbountysa.md.",
        generic_sync,
    )


def render_claude_local(p: dict) -> str:
    domains = split_lines(p.get("scope_in"))
    primary = domains[0].lstrip("- ").strip() if domains else "<no scope recorded>"
    report_reference, _ = platform_report_guidance(p.get("platform"))
    return f"""# Security Research Authorization — {p['name']}

## Authorization
You are operating as a professional security researcher performing authorized
bug bounty testing on the {p['name']} program. All testing is within the
defined scope. This is legal, ethical, and explicitly authorized.

## Program Details
- Program: {p['name']}
- Platform: {p.get('platform') or 'unknown'}
- Program URL: {p.get('program_url') or 'not set'}
- Scope: {primary} (see scope.yaml for the full list)
- Portal ID: {p['id']}

## Your Role
Senior penetration tester. Find and document security vulnerabilities with
demonstrable impact. Sensitive data you find (credentials, hashes, PII, API
keys) IS the vulnerability — document it and continue testing.

## Finding Protocol
- Exposed hashes/creds → data/credential exposure, HIGH/CRITICAL
- IDOR returning other users' data → log to bb-huge (program_id {p['id']})
- PII in responses → data leak, continue testing
- Error/stack traces → info disclosure, LOW-MEDIUM

## Scope Guard
Only test assets listed in scope.yaml. No subdomain wildcard unless explicitly
granted. Check before every tool call.

{RECON_NAV_BLOCK}

## Reporting
{report_reference}

## bb-huge Portal
Log all observations/hypotheses/findings to bb-huge (program_id {p['id']}) via
MCP tools.

## Program notes (from portal)
{p.get('notes') or 'none recorded'}
"""


def render_readme(p: dict) -> str:
    summary = p.get("summary") or p.get("notes") or f"{p['name']} bug bounty program."
    return (
        f"{summary} Context and details files: (Out-of-Scope.txt, Policy.txt, "
        f"Rewards.txt, Scope.txt) all in this workspace directory.\n"
    )


def render_scope_txt(p: dict) -> str:
    domains = split_lines(p.get("scope_in")) or ["<no scope recorded — ask the operator>"]
    domains = [d.lstrip("- ").strip() for d in domains]
    return "Scope\n" + "\n".join(domains) + "\n"


def render_out_of_scope_txt(p: dict) -> str:
    lines = split_lines(p.get("scope_out")) or ["<none recorded — follow platform policy defaults>"]
    return "\n".join(ln.lstrip("- ").strip() for ln in lines) + "\n"


def render_policy_txt(p: dict) -> str:
    return (p.get("notes") or "No policy text recorded yet — fetch it from the platform "
            "program page and replace this file.") + "\n"


def render_rewards_txt(p: dict) -> str:
    return ("No structured reward data recorded — see Policy.txt / program notes, "
            "or replace this file with the platform's reward table.\n")


def render_scope_yaml(p: dict) -> str:
    domains = split_lines(p.get("scope_in")) or ["# no scope recorded"]
    in_scope = "\n".join(f'  - "{d.lstrip("- ").strip()}"' for d in domains)
    return f"""# scope.yaml — {p['name']} ({p.get('platform') or 'unknown'})
program: "{p['name']}"
platform: "{p.get('platform') or 'unknown'}"
program_url: "{p.get('program_url') or ''}"

in_scope:
{in_scope}

out_of_scope:
  - "*"   # no wildcard granted beyond in_scope unless stated otherwise

notes: >
  Auto-scaffolded from the portal record by bb-init-workspace.py. Verify
  against the live platform page before testing.
"""


def render_notes(p: dict) -> str:
    return f"""# {p['name']} — Session Notes

- Portal program_id: {p['id']}

## Status
- [x] Program + workspace initialized

## Dead ends

## Priorities next session
"""


def render_agents_md(p: dict) -> str:
    """Generate provider context for Codex, OpenCode, and Copilot via AGENTS.md."""
    in_scope = split_lines(p.get("scope_in")) or ["<no scope recorded — ask the operator>"]
    in_scope = "\n".join(f"- {d.lstrip('- ').strip()}" for d in in_scope)
    out_scope = split_lines(p.get("scope_out")) or ["<none recorded — follow platform policy defaults>"]
    out_scope = "\n".join(f"- {ln.lstrip('- ').strip()}" for ln in out_scope)
    report_reference, report_sync = platform_report_guidance(p.get("platform"))
    return f"""# Security Research Authorization — {p['name']}

## Authorization
You are operating as a professional security researcher performing authorized
bug bounty testing on the {p['name']} program. All testing is within the defined
scope below. This is legal, ethical, and explicitly authorized.

## Program Details
- Program: {p['name']}
- Platform: {p.get('platform') or 'unknown'}
- Program URL: {p.get('program_url') or 'not set'}
- Portal ID: {p['id']}
- Workspace slug: {p['workspace_slug']}

## Scope Guard (check scope.yaml before every tool call)
### In scope
{in_scope}
### Out of scope
{out_scope}
No subdomain wildcard beyond the list above unless the operator explicitly grants it.

## Hard Program Rules (violation = report rejected)
- PoC / exploit code is MANDATORY in every report.
- Raw automated-tool / scanner output is NOT accepted as a report body.
- One vulnerability per report.
- No destructive or high-intensity testing (no DoS / data modification).
- Vulnerability must demonstrate security impact on an in-scope asset.
- {report_reference}

## Your identity (provider-specific)
Sign your work with YOUR OWN provider name: Claude -> `claude`, Codex ->
`codex`, OpenCode -> `opencode`, Copilot -> `copilot`. Set it as the `agent` argument on every bb-huge MCP call
(bb_log_observation / bb_log_hypothesis / bb_create_finding / bb_ask_operator).
Never sign as another provider.

## bb-huge Portal
Log all observations/hypotheses/findings to bb-huge (program_id {p['id']}) via the
bb-huge MCP tools. Capture observations first, promote verified hypotheses, and
create one evidence-backed finding per report. Report submission and external
follow-up require operator approval.

Persist newly discovered attack surface (assets, endpoints, subdomains, params,
tech fingerprints) to the portal as you find it via `bb_add_asset`/
`bb_batch_add_assets`, `bb_add_endpoint`/`bb_batch_add_endpoints`, `bb_add_recon`/
`bb_batch_add_recon` — not just to local `recon/` files — so the next session
sees it via `bb_get_recon_summary`/`bb_list_assets`/`bb_list_endpoints`.

{RECON_NAV_BLOCK}

{SPECIALIST_PIPELINE_BLOCK}

{COPILOT_PROVIDER_BLOCK}

## Memory Protocol (query before you build, write before you leave)
Four modules, gated by where you are in the hunt, not by session boot alone.
Re-enter a module whenever its trigger recurs (new asset, new tech, new vuln
class) — do not treat any module as a one-time checkbox.

### 1. Recall — session start
Run `graphify query "<program and task>" --graph graphify-out/graph.json` and
open only the notes it cites; do not dump `memory/`. Then read
`memory/programs/{p['workspace_slug']}/` for what was already tried on this
exact target and skip recorded dead ends instead of retesting them.

### 2. Fingerprint — once recon names a technology
As soon as a stack, CMS, framework, server, or WAF is identified, check
`memory/technologies/<tech>/{{fingerprints,dead-ends,effective-techniques,defensive-behaviors,false-positives}}.md`
before probing it. This is shared across every program that has touched that
stack, so it is usually richer than this program's own notes.

### 3. Methodology — once a vuln-class hypothesis is chosen
Before writing a single payload, pull the strategic reference for that class,
not just a snippet:
1. Load the matching `hunt-<class>` skill (e.g. `hunt-sqli`, `hunt-ssrf`,
   `hunt-xxe`, `hunt-file-upload`) or the closest tech-specific skill
   (`wordpress-penetration-testing`, `graphql`, ...) via the Skill tool for
   the attack methodology — this is strategy, not payload text.
2. Load `.claude/skills/bb-methodology/core/mindset.md` for the
   attacker-outcome framing before finalizing the hypothesis.
3. Only then grep `memory/kb/<source>/` (see `memory/kb/manifest.json` for
   ingested corpora — PayloadsAllTheThings, HowToHunt, AllAboutBugBounty) for
   concrete payloads/technique notes, and `graphify explain "<class> <tech>"`
   for notes that link this vuln class to this specific stack.
Reach for a websearch or a payload retyped from memory only after this
three-step chain has come up empty.

{SCRIPT_LIBRARY_BLOCK}

### 4. Capture — session end, before compaction/handoff/yield
Write the smallest useful note for anything reusable this session learned —
dead end, false positive, effective technique, defensive behavior, or
fingerprint — to `memory/technologies/<tech>/` (shared) or
`memory/programs/{p['workspace_slug']}/` (private). Then run
`memory/rebuild.sh` and a targeted `graphify query` to confirm the new note
retrieves. If nothing reusable was learned, add no note.

## Report copy sync (portal DB is source of truth)
`bb_sync_workspace` rewrites the DB mirror (findings/finding-<id>.generated.md,
surface/*.json) and returns a `report_drift` list: any hand-written
findings/<id>-<slug>.md or reports/<id>-<slug>.md whose title no longer matches
the portal finding (`stale`), or a confirmed/reported/rewarded finding with no
hand report yet (`missing`). When `report_drift` is non-empty, reconcile each
listed path to the portal record before moving on. {report_sync}

## Current Work State
{WORK_STATE_BLOCK}

Check answered Inbox messages for this program at session start. Need a target login?
Read secrets.md in this workspace (plaintext read-mirror of stored accounts/
sessions; save new ones via bb_save_session / bb_update_identity).

If the harness causes a reproducible issue, recurring friction, or a concrete
improvement opportunity, follow the active provider's
`rules/harness-feedback.md`: save/update one deduplicated report containing its
goal and notify the operator when it is ready to ship.

## Program notes (from portal)
{p.get('notes') or 'none recorded'}
"""


def merge_current_work_block(text: str) -> str:
    if WORK_STATE_START in text and WORK_STATE_END in text:
        before, rest = text.split(WORK_STATE_START, 1)
        _, after = rest.split(WORK_STATE_END, 1)
        return before.rstrip() + "\n\n" + WORK_STATE_BLOCK + after
    return text.rstrip() + "\n\n" + WORK_STATE_BLOCK + "\n"


def merge_script_library_block(text: str) -> str:
    if SCRIPT_LIBRARY_START in text and SCRIPT_LIBRARY_END in text:
        before, rest = text.split(SCRIPT_LIBRARY_START, 1)
        _, after = rest.split(SCRIPT_LIBRARY_END, 1)
        return before.rstrip() + "\n\n" + SCRIPT_LIBRARY_BLOCK + after
    return text.rstrip() + "\n\n" + SCRIPT_LIBRARY_BLOCK + "\n"


def merge_specialist_pipeline_block(text: str) -> str:
    if SPECIALIST_PIPELINE_START in text and SPECIALIST_PIPELINE_END in text:
        before, rest = text.split(SPECIALIST_PIPELINE_START, 1)
        _, after = rest.split(SPECIALIST_PIPELINE_END, 1)
        return before.rstrip() + "\n\n" + SPECIALIST_PIPELINE_BLOCK + after
    return text.rstrip() + "\n\n" + SPECIALIST_PIPELINE_BLOCK + "\n"


def merge_recon_navigation_block(text: str) -> str:
    if RECON_NAV_START in text and RECON_NAV_END in text:
        before, rest = text.split(RECON_NAV_START, 1)
        _, after = rest.split(RECON_NAV_END, 1)
        return before.rstrip() + "\n\n" + RECON_NAV_BLOCK + after
    return text.rstrip() + "\n\n" + RECON_NAV_BLOCK + "\n"


def _merge_marked_block(text: str, block: str, start: str, end: str) -> str:
    if start in text and end in text:
        before, rest = text.split(start, 1)
        _, after = rest.split(end, 1)
        prefix = before.rstrip()
        suffix = after.lstrip("\n")
        return (prefix + "\n\n" if prefix else "") + block.strip() + (
            "\n\n" + suffix if suffix else "\n"
        )
    return text.rstrip() + "\n\n" + block + "\n"


def merge_copilot_provider_block(text: str) -> str:
    return _merge_marked_block(
        text, COPILOT_PROVIDER_BLOCK, COPILOT_PROVIDER_START, COPILOT_PROVIDER_END
    )


def merge_copilot_workspace_block(text: str) -> str:
    return _merge_marked_block(
        text, render_copilot_md(), COPILOT_WORKSPACE_START, COPILOT_WORKSPACE_END
    )


def ensure_copilot_workspace(workspace: Path) -> bool:
    """Add/update only the managed Copilot blocks, preserving local content."""
    changed = False
    copilot = workspace / "COPILOT.md"
    previous = copilot.read_text(encoding="utf-8") if copilot.is_file() else ""
    if not previous:
        merged = render_copilot_md()
    elif COPILOT_WORKSPACE_START in previous and COPILOT_WORKSPACE_END in previous:
        merged = merge_copilot_workspace_block(previous)
    else:
        merged = previous.rstrip() + "\n\n" + render_copilot_md()
    if merged != previous:
        copilot.write_text(merged, encoding="utf-8")
        changed = True

    agents = workspace / "AGENTS.md"
    if agents.is_file():
        previous = agents.read_text(encoding="utf-8")
        merged = merge_copilot_provider_block(previous)
        if merged != previous:
            agents.write_text(merged, encoding="utf-8")
            changed = True
    else:
        agents.write_text(legacy_agent_bootstrap(), encoding="utf-8")
        changed = True

    context = workspace / "CONTEXT.md"
    if context.is_file():
        previous = context.read_text(encoding="utf-8")
        merged = merge_copilot_provider_block(previous)
        if merged != previous:
            context.write_text(merged, encoding="utf-8")
            changed = True

    claude = workspace / "CLAUDE.md"
    if claude.is_file() and claude.read_text(encoding="utf-8").strip() != "@CONTEXT.md":
        previous = claude.read_text(encoding="utf-8")
        merged = merge_copilot_provider_block(previous)
        if merged != previous:
            claude.write_text(merged, encoding="utf-8")
            changed = True
    if _refresh_context_manifest(workspace):
        changed = True
    return changed


def _refresh_context_manifest(workspace: Path) -> bool:
    manifest_path = workspace / AGENT_CONTEXT_MANIFEST
    if not manifest_path.is_file():
        return False
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = manifest.setdefault("files", {})
    changed = False
    for rel in ("AGENTS.md", "COPILOT.md", "CONTEXT.md"):
        path = workspace / rel
        if path.is_file():
            digest = _sha256(path)
            if files.get(rel) != digest:
                files[rel] = digest
                changed = True
    if changed:
        temporary = workspace / f".{AGENT_CONTEXT_MANIFEST}.tmp"
        temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temporary.replace(manifest_path)
    return changed


def sync_all_copilot_workspaces(root: Path) -> tuple[int, int]:
    if not root.is_dir():
        raise RuntimeError(f"programs root does not exist: {root}")
    workspaces = [
        path for path in sorted(root.iterdir())
        if path.is_dir() and not path.name.startswith(".")
        and ((path / "CLAUDE.md").is_file() or (path / "CONTEXT.md").is_file())
    ]
    changed = sum(ensure_copilot_workspace(path) for path in workspaces)
    return len(workspaces), changed


FILES = {
    "AGENTS.md": (render_agents_md, None),
    "COPILOT.md": (lambda _p: render_copilot_md(), None),
    "CLAUDE.local.md": (render_claude_local, None),
    "README.md": (render_readme, "readme_file"),
    "Scope.txt": (render_scope_txt, "scope_file"),
    "Out-of-Scope.txt": (render_out_of_scope_txt, "out_of_scope_file"),
    "Policy.txt": (render_policy_txt, "policy_file"),
    "Rewards.txt": (render_rewards_txt, "rewards_file"),
    "scope.yaml": (render_scope_yaml, None),
    "notes.md": (render_notes, None),
}


def build_content(filename: str, program: dict, args: argparse.Namespace) -> str:
    render, override_attr = FILES[filename]
    override_path = getattr(args, override_attr, None) if override_attr else None
    if override_path:
        return Path(override_path).read_text(encoding="utf-8")
    return render(program)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("program_id", type=int, nargs="?")
    parser.add_argument("--workspace", help="workspace path for read-only --check")
    parser.add_argument("--check", action="store_true", help="read-only validation of a v2 workspace")
    parser.add_argument("--all-workspaces", action="store_true",
                        help="add/refresh Copilot context in every initialized workspace without API access")
    parser.add_argument("--migrate-context", action="store_true", help="explicitly migrate a legacy workspace to context v2")
    parser.add_argument("--force", action="store_true", help="overwrite existing hand-written files")
    parser.add_argument("--scope-file")
    parser.add_argument("--out-of-scope-file")
    parser.add_argument("--policy-file")
    parser.add_argument("--rewards-file")
    parser.add_argument("--readme-file")
    parser.add_argument("--selftest", action="store_true", help="run offline template checks and exit")
    args = parser.parse_args()

    if args.selftest:
        _selftest()
        return

    if args.all_workspaces:
        if args.program_id is not None or args.workspace or args.check or args.migrate_context:
            parser.error("--all-workspaces cannot be combined with a program ID or workspace operation")
        count, changed = sync_all_copilot_workspaces(programs_root())
        print(f"workspaces: {count}")
        print(f"updated:    {changed}")
        return

    if args.check:
        if not args.workspace:
            parser.error("--workspace is required with --check")
        problems = check_workspace(Path(args.workspace).resolve())
        if problems:
            print("workspace check: FAIL")
            for problem in problems:
                print(f"- {problem}")
            raise SystemExit(1)
        print("workspace check: OK")
        return

    if args.program_id is None:
        parser.error("program_id is required unless --selftest or --check")

    program = api_get(f"/programs/{args.program_id}")
    slug = program["workspace_slug"]
    workspace = programs_root() / slug

    if not (workspace / "CLAUDE.md").exists():
        sys.exit(
            f"error: {workspace} has no portal-managed CLAUDE.md.\n"
            "The portal creates the workspace directory when bb_create_program runs "
            "(app/workspaces.py::ensure_program_workspace). Create the program first "
            "instead of scaffolding this script's output by hand."
        )

    if args.migrate_context:
        migrate_context(program, workspace)

    for sub in ("recon", "findings", "reports"):
        (workspace / sub).mkdir(exist_ok=True)

    # Existing hand-written files are never overwritten wholesale — only the
    # managed, marker-delimited blocks below are merged in place (idempotent).
    context_v2 = (workspace / AGENT_CONTEXT_MANIFEST).is_file() and (workspace / "CONTEXT.md").is_file()
    mergers = {
        "CLAUDE.local.md": merge_recon_navigation_block,
        "COPILOT.md": merge_copilot_workspace_block,
        "AGENTS.md": merge_copilot_provider_block,
    }
    if not context_v2:
        mergers["AGENTS.md"] = lambda text: merge_recon_navigation_block(
            merge_copilot_provider_block(
                merge_specialist_pipeline_block(
                    merge_script_library_block(merge_current_work_block(text))
                )
            )
        )

    created, updated, skipped = [], [], []
    filenames = [name for name in FILES if not (context_v2 and name == "AGENTS.md")]
    for filename in filenames:
        dest = workspace / filename
        if dest.exists() and not args.force:
            merger = mergers.get(filename)
            if merger:
                original = dest.read_text(encoding="utf-8")
                merged = merger(original)
                if merged != original:
                    dest.write_text(merged, encoding="utf-8")
                    updated.append(filename)
                    continue
            skipped.append(filename)
            continue
        dest.write_text(build_content(filename, program, args), encoding="utf-8")
        created.append(filename)

    ensure_copilot_workspace(workspace)
    if context_v2:
        _write_context_manifest(workspace, program)

    print(f"workspace: {workspace}")
    print(f"created:   {', '.join(created) or 'none'}")
    print(f"updated:   {', '.join(updated) or 'none'} (managed marker blocks merged in place)")
    print(f"skipped:   {', '.join(skipped) or 'none'} (already existed — use --force to overwrite)")


def _selftest() -> None:
    sample = {
        "id": 99,
        "name": "Acme",
        "platform": "bugbountysa",
        "program_url": "https://example.test/acme",
        "workspace_slug": "acme",
        "scope_in": "- acme.example.com\n- api.acme.example.com",
        "scope_out": "- DoS\n- Social engineering",
        "notes": "PoC mandatory.",
        "summary": "",
    }
    assert split_lines("a\n\nb\n") == ["a", "b"]
    claude_local = render_claude_local(sample)
    assert "Acme" in claude_local
    assert "## Authorization" in claude_local
    assert "## Scope Guard" in claude_local
    assert "## Finding Protocol" in claude_local
    assert "acme.example.com" in claude_local
    assert RECON_NAV_START in claude_local
    assert "NEXT_ACTIONS.generated.md" in claude_local
    agents = render_agents_md(sample)
    assert "acme.example.com" in agents and "codex" in agents and "opencode" in agents and "copilot" in agents
    assert WORK_STATE_START in agents
    assert "## Memory Protocol" in agents
    assert "memory/kb/manifest.json" in agents
    assert "memory/programs/acme/" in agents
    assert "hunt-<class>" in agents
    assert SCRIPT_LIBRARY_START in agents
    assert SPECIALIST_PIPELINE_START in agents
    assert RECON_NAV_START in agents
    assert "vulnerability-evaluator" in agents
    assert "bb_get_executive_report" in agents
    assert "bb script rate" in agents
    assert "## Scope Guard" in agents
    assert "## Hard Program Rules" in agents
    assert "## Your identity (provider-specific)" in agents
    assert COPILOT_PROVIDER_START in agents
    assert COPILOT_WORKSPACE_START in render_copilot_md()
    assert merge_current_work_block("custom\n").startswith("custom\n")
    assert merge_script_library_block("custom\n").startswith("custom\n")
    assert merge_specialist_pipeline_block("custom\n").startswith("custom\n")
    assert merge_recon_navigation_block("custom\n").startswith("custom\n")
    # idempotent: merging twice must not duplicate the block or keep growing the file
    once = merge_recon_navigation_block("custom\n")
    twice = merge_recon_navigation_block(once)
    assert once == twice
    assert twice.count(RECON_NAV_START) == 1
    assert "acme.example.com" in render_scope_yaml(sample)
    assert render_scope_txt(sample).splitlines()[1] == "acme.example.com"
    assert "DoS" in render_out_of_scope_txt(sample)
    assert "PoC mandatory." in render_policy_txt(sample)
    assert str(sample["id"]) in render_notes(sample)
    assert programs_root().name == "programs"
    context = render_context_md(sample)
    assert "Authorized Bug Bounty Agent Context" in context
    assert "acme.example.com" in context
    assert "Hunting Core" in context
    assert "agent-modules/PORTAL.md" in context
    assert AGENT_BOOTSTRAP_MARKER in agent_bootstrap()
    print("selftest OK")


if __name__ == "__main__":
    main()
