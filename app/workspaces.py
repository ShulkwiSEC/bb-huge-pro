"""Program workspace creation and agent context contracts."""

import hashlib
import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app
import yaml

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
GITIGNORE_START = "# bb-huge managed ignores: start"
GITIGNORE_END = "# bb-huge managed ignores: end"
AGENT_CONTEXT_VERSION = "3.0"
AGENT_CONTEXT_MANIFEST = ".agent-context-manifest.json"
AGENT_BOOTSTRAP_MARKER = "<!-- bb-huge:managed-agent-bootstrap -->"
LEGACY_AGENT_BOOTSTRAP_MARKER = "<!-- bb-huge:managed-legacy-agent-bootstrap -->"
AGENT_CONTEXT_MARKER = "> bb-huge context architecture v3."
REQUIRED_CONTEXT_MODULES = (
    "HUNTING_CORE.md", "MEMORY.md", "PORTAL.md", "RECON.md",
    "CONTINUITY.md", "REPORTING.md", "SWARM.md",
)
GITIGNORE_BLOCK = f"""{GITIGNORE_START}
.env*
secrets.md
.opencode
.agents
.mcp.json
memory
graphify-out
*.log
__pycache__/
.pytest_cache/
.bb-console-history.jsonl
PROGRESS.md
agent-modules
{GITIGNORE_END}"""


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    if not slug:
        raise ValueError("workspace_slug must contain a letter or number")
    return slug


def choose_workspace_slug(name: str, requested: str | None = None) -> str:
    from .models import Program

    slug = requested.strip() if requested else slugify(name)
    if not SLUG_RE.fullmatch(slug):
        raise ValueError("workspace_slug must be lowercase kebab-case")
    if Program.query.filter_by(workspace_slug=slug).first():
        raise ValueError("workspace_slug is already in use")
    return slug


def _ensure_symlink(link: Path, target: Path, *, directory: bool = False) -> None:
    """Create the link once, tolerating other scan children racing on the same workspace.

    One lstat decides what is there: checking is_symlink() then exists() lets a link created by
    another process in between read as "exists and is not a symlink".
    """
    try:
        mode = os.lstat(link).st_mode
    except FileNotFoundError:
        pass
    else:
        if not stat.S_ISLNK(mode):
            raise RuntimeError(f"{link} exists and is not a symlink")
        if link.resolve() != target:
            raise RuntimeError(f"{link} points to the wrong target")
        return
    try:
        link.symlink_to(Path(os.path.relpath(target, link.parent)), target_is_directory=directory)
    except FileExistsError:  # created by another process between lstat and symlink
        if not link.is_symlink() or link.resolve() != target:
            raise


def _ensure_overlay(link: Path, target: Path) -> None:
    """Link generated provider files while preserving workspace-owned siblings."""
    if link.is_symlink():
        if link.resolve() != target.resolve():
            raise RuntimeError(f"{link} points to the wrong target")
        return
    if target.is_dir():
        if link.exists() and not link.is_dir():
            raise RuntimeError(f"{link} exists and is not a directory")
        if not link.exists():
            _ensure_symlink(link, target, directory=True)
            return
        for child in target.iterdir():
            _ensure_overlay(link / child.name, child)
        return
    _ensure_symlink(link, target)


def _write_workspace_ignore(workspace: Path) -> None:
    """Write the workspace's .gitignore (so grep/rg/fd skip generated/symlinked
    paths) without versioning the workspace itself: it's not a Git repo."""
    ignore = workspace / ".gitignore"
    text = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
    if GITIGNORE_START in text and GITIGNORE_END in text:
        before, rest = text.split(GITIGNORE_START, 1)
        _, after = rest.split(GITIGNORE_END, 1)
        text = before.rstrip() + "\n\n" + GITIGNORE_BLOCK + after
    else:
        text = text.rstrip() + ("\n\n" if text.strip() else "") + GITIGNORE_BLOCK + "\n"
    ignore.write_text(text, encoding="utf-8")


def platform_report_guidance(platform: str | None) -> tuple[str, str]:
    """(reference line, submission/sync line) for the program's platform.

    Keeps the generated opencode.md/AGENTS.md pointing at the right report-style
    reference and platform-correct submission mechanics, instead of assuming
    one platform for every program.
    """
    key = (platform or "").lower().replace(" ", "").replace("-", "").replace(".", "")
    generic_sync = (
        "The submitted platform report is NOT auto-synced. When the portal finding "
        "differs from the submitted copy, prepare a fresh platform-format draft and "
        "flag the mismatch to the operator via `bb_ask_operator`. External submission "
        "and follow-up always require operator approval."
    )
    references = {
        "bugbountysa": "`.opencode/references/report-style-bugbountysa.txt` (platform notes only; write the report as standard Markdown. Pushed reports are irreversible, never push without operator approval)",
        "hackerone": "`.opencode/references/report-style-hackerone.md` (Markdown supported)",
        "bugcrowd": "`.opencode/references/report-style-bugcrowd.md` (Markdown; VRT drives P1–P5 severity)",
        "intigriti": "`.opencode/rules/intigriti.md` + `.opencode/skills/bb-huge/references/intigriti-report-writing.md`",
        "yeswehack": "`.opencode/references/report-style-yeswehack.md` (plus the official `ywh:write`/`ywh:triage`/`ywh:gotchas` skills)",
        "inspectiv": "`.opencode/references/report-style-inspectiv.md` (Markdown supported; triage-assigned severity, mandatory PoC video+screenshots+code, `X-Inspectiv-Tester` header on all traffic)",
        "hackenproof": "`.opencode/references/report-style-hackenproof.md` (Markdown supported; own severity taxonomy, no Informational tier; no submission API/MCP — web-dashboard-only)",
    }
    ref = references.get(key)
    if ref:
        return (
            f"Report format: read {ref} and the quality bar in "
            "`.opencode/references/report-example-bugbountysa.md` before writing.",
            generic_sync,
        )
    return (
        "Report format: pick the reference matching this program's platform under "
        "`.opencode/references/` (or read the platform's official reporting docs if none "
        "exists). Use the quality bar in "
        "`.opencode/references/report-example-bugbountysa.md`.",
        generic_sync,
    )


def _managed_prompt(program) -> str:
    report_reference, report_sync = platform_report_guidance(program.platform)
    return f"""# {program.name} — bbhunt program specialist

Program ID: {program.id}
Workspace slug: {program.workspace_slug}
Platform: {program.platform}
Field: {program.field}
Program URL: {program.program_url or "not set"}

## Authorization and scope

Work only on assets explicitly listed below. Treat everything else as out of scope.

### In scope

{program.scope_in or "No scope has been recorded. Stop and ask the operator before testing."}

### Out of scope

{program.scope_out or "No exclusions have been recorded; still follow the platform policy and avoid destructive testing."}

## Program policy

{program.notes or "Read the local policy files before testing."}

## Evaluation and reporting pipeline

- The lead owns claims, routing, Current Work State, review, and operator gates. Pass compact portal IDs,
  immutable evidence references, current fingerprints, and exact scope constraints to specialists;
  never paste broad credentials, unrelated histories, or raw vault contents into a handoff.
- Route finding lifecycle assessment to `vulnerability-evaluator` as the Triage Specialist. It selects
  the evidence profile, records or verifies immutable TestRuns and the canonical draft, runs the
  bounded adversarial check, and invokes `bb_evaluate_vulnerability`. The portal's `vuln-eval-2`
  result is the sole authority for decision, severity, reason codes, and lifecycle state.
- Dispatch `report-writer` only after the finding has a current, non-stale `TRIAGED` evaluation for
  the exact draft. It formats the platform-ready report or narrates the deterministic
  `bb_get_executive_report` snapshot; it must not recalculate or override lifecycle, severity,
  finding counts, or remediation state. Stale or missing proof returns to the lead/Triage Specialist.
- Run triage and writing sequentially for the same finding. Parallelize at most three independent,
  already-claimed findings. The lead refetches portal state and verifies returned record IDs before
  accepting either handoff. External submission and follow-up remain operator-only.

## Workflow

- Load the OpenCode harness (`.opencode/`) and use the `bb-huge` MCP tools with program ID {program.id}.
- Attribute provider-authored Portal mutations to the `opencode` runtime identity.
- Start or resume with the provider-neutral checklist in `.opencode/skills/bb-huge/references/interactive-session-resume.md`.
- If the operator supplied a terminal objective, keep it active across provider turns. A missing session, CAPTCHA, tool failure, empty queue, or blocked endpoint pauses only that branch: record it and rotate to independent in-scope work. Do not declare the hunt blocked, complete, exhausted, or finished without verified success or explicit operator approval; scope, policy, safety, authorization expiry, and legal boundaries still apply.
- The top-level session is the lead orchestrator: route specialist work through
  its harness coordinator registry and orchestration rules instead of doing it inline.
- Claim queued work before delegation and release failed or timed-out claims.
- Use the Observe → Orient → Decide → Act → Verify cycle in the
  active provider's orchestration rules. Re-call `bb_claim_work_item` with the
  same owner to renew long tasks; only the matching owner releases a claim.
- Read local policy/scope files before active testing. Never expand wildcard scope by assumption.
- Need a target login? Read `secrets.md` in this workspace — it holds every stored account (email/login creds) and captured session (cookies/headers) for this program in plaintext, refreshed by the portal. Save new sessions/creds with `bb_save_session` / `bb_update_identity`; that file is a read mirror (do not hand-edit).
- Read `PROGRESS.md` on resume and reconcile its next action with current Portal records.
- Update `PROGRESS.md` when the goal, completed work, decisions, open questions, blockers, or
  next action materially changes, and before compaction, handoff, or yield. Keep it compact; it is
  not a transcript or event log.
- Retrieve only task-relevant Portal and Memory information, then use
  `./bb-context assemble --task "<exact action>" --token-budget <N> --source <kind:ref=file>`
  to build bounded specialist context.
- Workers return focused results to the lead. The lead validates and integrates them into Portal,
  Memory when reusable, and `PROGRESS.md`; portal claims remain authoritative.
- Workspace artifacts (findings, reports, recon) are plain files, not a Git repository. Never
  create a Git commit anywhere without explicit operator authorization.
- (target graph) `graphify query` reads ONLY the shared KB graph (memory, skills, past reports), never this target's recon. For hosts, ports, endpoints, tech and CVEs run `graphify query "<host or tech>" --graph recon/GRAPH.graphify.json` (also `path`/`explain`); the query matches node labels, so use real hostnames, and an empty answer means the node does not exist. Output is large: narrow to one host or add `--budget`. Use both graphs: recon for target facts, shared for methodology.
- (scoped evidence) If the operator provides a scoped knowledge session, use `bb_knowledge_search` for approved shared documents and this program's authorized evidence. Check the source revision and freshness before citing it.
- (recall) At session start, run `graphify query "<program and task>" --graph graphify-out/graph.json`, then open only the relevant notes it cites; then read `memory/programs/{program.workspace_slug}/` for prior work on this exact target.
- (fingerprint) Once recon names a technology/stack/CMS/WAF, check `memory/technologies/<tech>/{{fingerprints,dead-ends,effective-techniques,defensive-behaviors,false-positives}}.md` before probing it — shared across every program on that stack.
- (methodology) Before testing a vuln-class hypothesis: load the matching `hunt-<class>` skill (or closest tech-specific skill) plus `.opencode/skills/bb-methodology/core/mindset.md` for the attack strategy, then grep `memory/kb/<source>/` (see `memory/kb/manifest.json`) for concrete payloads/technique notes and `graphify explain "<class> <tech>"` for cross-links. Only reach for a websearch or a retyped payload after that chain comes up empty.
- (script library) Load the active provider's `script-library` skill. Find shared methods with `bb script retrieve <tech>`, `bb script query <vulnerability>`, or `bb graph retrieve-method "<need>"`; open the cited README and verify required context before execution. After a method is actually tried, record safe feedback with `bb script rate <method> --like|--dislike --reason "<why>"`; inspect prior feedback with `bb script score <method>`. Never put secrets, PII, tokens, or raw target data in feedback.
- (capture) At session end, put evidence-backed durable knowledge — dead ends, effective techniques, fingerprints, defensive behaviors, false positives — in `memory/technologies/<tech>/` or `memory/programs/{program.workspace_slug}/`; if it changes, run `memory/rebuild.sh` and a targeted `graphify query` to verify retrieval.
- If the harness causes a reproducible issue, repeated friction, or a concrete improvement opportunity, follow `.opencode/rules/harness-feedback.md`: save/update one deduplicated report with its goal and notify the operator when it is ready to ship.
- Keep only critical note references in `PROGRESS.md`.
- Check answered Inbox messages for this program at session start. Use `bb_ask_operator` for operator-only decisions and record its returned ID; the call does not block.
- Capture observations first, promote verified hypotheses, and create one evidence-backed finding per report.
- Persist newly discovered attack surface (assets, endpoints, subdomains, params, tech fingerprints) to the portal as you find it via `bb_add_asset`/`bb_batch_add_assets`, `bb_add_endpoint`/`bb_batch_add_endpoints`, `bb_add_recon`/`bb_batch_add_recon` — not just to local `recon/` files — so the next session sees it via `bb_get_recon_summary`/`bb_list_assets`/`bb_list_endpoints`.
- {report_reference}
- Keep the report copies in sync (portal DB is the source of truth). `bb_sync_workspace` rewrites the DB mirror (`findings/finding-<id>.generated.md`, `surface/*.json`) and returns a `report_drift` list: any hand-written `findings/<id>-<slug>.md` or `reports/<id>-<slug>.md` whose title no longer matches the portal finding (`stale`), or a confirmed/reported/rewarded finding with no hand report yet (`missing`). When `report_drift` is non-empty, reconcile each listed path to the portal record before moving on.
- {report_sync}
- Report submission and external follow-up require operator approval.

Put hand-written program instructions in `opencode.local.md`; this managed file is regenerated from the portal.
"""


def _context_source_dir(harness_root: Path) -> Path:
    # Deliberately NOT under harness_root: CONTEXT.md and agent-modules/*.md
    # are one shared, provider-agnostic asset read by whichever provider is
    # working a program, not harness-specific content. See
    # app/workspace_context/README.md and .opencode/rules/harness-integrity.md
    # — keeping this under a specific provider's directory would make
    # program-workspace creation break if that one harness were deleted.
    return Path(__file__).resolve().parent / "workspace_context"


def _context_v2_enabled(workspace: Path) -> bool:
    """New workspaces use v2; existing legacy workspaces stay legacy until migrated.

    A manifest or CONTEXT.md marks an explicitly migrated workspace. Merely updating
    the general harness therefore cannot rewrite an existing program such as BMC.
    """
    if (workspace / AGENT_CONTEXT_MANIFEST).is_file():
        return True
    context = workspace / "CONTEXT.md"
    if context.is_file() and AGENT_CONTEXT_MARKER in context.read_text(encoding="utf-8", errors="replace"):
        return True
    return not (workspace / "opencode.md").exists()


def _read_context_source(context_dir: Path, name: str) -> str:
    path = context_dir / name
    if not path.is_file():
        raise RuntimeError(f"missing bb-huge context source: {path}")
    return path.read_text(encoding="utf-8")


def _render_context(program, context_dir: Path) -> str:
    template = _read_context_source(context_dir, "CONTEXT.template.md")
    hunting_core = _read_context_source(context_dir, "HUNTING_CORE.md").strip()
    report_reference, report_sync = platform_report_guidance(program.platform)
    replacements = {
        "{{PROGRAM_NAME}}": str(program.name),
        "{{PLATFORM}}": str(program.platform or "unknown"),
        "{{PROGRAM_URL}}": str(program.program_url or "not set"),
        "{{PORTAL_ID}}": str(program.id),
        "{{SLUG}}": str(program.workspace_slug),
        "{{FIELD}}": str(program.field or "web"),
        "{{SCOPE_IN}}": str(program.scope_in or "No scope has been recorded. Stop and ask the operator before testing."),
        "{{SCOPE_OUT}}": str(program.scope_out or "No exclusions have been recorded; still follow platform policy and avoid destructive testing."),
        "{{PROGRAM_POLICY}}": str(program.notes or "Read the local policy files before testing."),
        "{{REPORT_REFERENCE}}": report_reference,
        "{{REPORT_SYNC}}": report_sync,
        "{{HUNTING_CORE}}": hunting_core,
    }
    for token, value in replacements.items():
        template = template.replace(token, value)
    unresolved = re.findall(r"{{[A-Z0-9_]+}}", template)
    if unresolved:
        raise RuntimeError(f"unresolved context template tokens: {sorted(set(unresolved))}")
    return template.rstrip() + "\n"


def _agent_bootstrap() -> str:
    return f"""{AGENT_BOOTSTRAP_MARKER}
# Agent bootstrap gate
Before hunting, target-network, recon, portal mutation, or reporting work, read and follow `./CONTEXT.md` in full.
`CONTEXT.md` is the canonical program execution context; this file is only a provider bootstrap.
Load `agent-modules/*.md` only when `CONTEXT.md` says the corresponding trigger has fired.
Use the `opencode` runtime identity for provider-authored portal mutations.
"""


def _legacy_agent_bootstrap() -> str:
    return f"""{LEGACY_AGENT_BOOTSTRAP_MARKER}
# Program workspace provider bootstrap
Before bounty work, read `CONTEXT.md` if present or otherwise read `opencode.md`
and `scope.yaml` for the authoritative program authorization and scope. Use the
actual provider identity for Portal mutations; shared policy remains in the
canonical bb-huge harness.
"""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_context_manifest(workspace: Path, program, context_dir: Path) -> None:
    files = {}
    for rel in ("CONTEXT.md", "opencode.md", "AGENTS.md"):
        path = workspace / rel
        if path.is_file():
            files[rel] = _sha256(path)
    for name in REQUIRED_CONTEXT_MODULES:
        path = context_dir / name
        if path.is_file():
            files[f"agent-modules/{name}"] = _sha256(path)
    manifest = {
        "schema": 1,
        "architecture": "bb-huge-program-context",
        "version": AGENT_CONTEXT_VERSION,
        "program_id": program.id,
        "workspace_slug": program.workspace_slug,
        "managed_by": "app/workspaces.py::ensure_program_workspace",
        "files": files,
    }
    _atomic_write(workspace / AGENT_CONTEXT_MANIFEST, json.dumps(manifest, indent=2, sort_keys=True) + "\n")


def _write_context_v2(workspace: Path, program, harness_root: Path) -> None:
    context_dir = _context_source_dir(harness_root)
    for name in ("CONTEXT.template.md",) + REQUIRED_CONTEXT_MODULES:
        _read_context_source(context_dir, name)
    _ensure_symlink(workspace / "agent-modules", context_dir, directory=True)

    _atomic_write(workspace / "CONTEXT.md", _render_context(program, context_dir))
    _atomic_write(workspace / "opencode.md", "@CONTEXT.md\n")

    agents = workspace / "AGENTS.md"
    if not agents.exists() or AGENT_BOOTSTRAP_MARKER in agents.read_text(encoding="utf-8", errors="replace"):
        _atomic_write(agents, _agent_bootstrap())

    _write_context_manifest(workspace, program, context_dir)


def _initial_current_work(program) -> str:
    return f"""# Current Work State — {program.name}

## Current goal
Resume the requested work for this program.

## Completed work
- None recorded.

## Important decisions
- None recorded.

## Open questions
- None recorded.

## Blockers
- None recorded.

## Next action
Load the program brief and local scope/policy, then choose one bounded task.

## Critical references
- Portal program ID: {program.id}
"""


def ensure_program_workspace(program) -> Path:
    if not SLUG_RE.fullmatch(program.workspace_slug or ""):
        raise ValueError("invalid program workspace_slug")

    programs_root = Path(current_app.config["PROGRAMS_ROOT"]).resolve()
    harness_root = Path(current_app.config["HARNESS_ROOT"]).resolve()
    workspace = (programs_root / program.workspace_slug).resolve()
    if workspace.parent != programs_root:
        raise ValueError("program workspace escapes PROGRAMS_ROOT")

    workspace.mkdir(parents=True, exist_ok=True)
    repo_root = harness_root.parent
    graph_root = repo_root / "graphify-out"
    graph_root.mkdir(exist_ok=True)
    _ensure_symlink(workspace / ".opencode", harness_root, directory=True)
    agents_root = repo_root / ".agents"
    if agents_root.is_dir():
        _ensure_symlink(workspace / ".agents", agents_root, directory=True)
    mcp_source = repo_root / ".mcp.json"
    mcp_link = workspace / ".mcp.json"
    if mcp_source.is_file():
        _ensure_symlink(mcp_link, mcp_source)
    elif mcp_link.is_symlink() and mcp_link.resolve() == mcp_source:
        mcp_link.unlink()
    _ensure_symlink(workspace / "memory", repo_root / "memory", directory=True)
    _ensure_symlink(workspace / "graphify-out", graph_root, directory=True)
    _ensure_symlink(workspace / "bb-context", repo_root / "scripts" / "bb-context")
    _write_workspace_ignore(workspace)

    if _context_v2_enabled(workspace):
        _write_context_v2(workspace, program, harness_root)
    else:
        # Backward compatibility: updating the general harness must not silently
        # migrate an existing program workspace. Legacy programs keep their managed
        # opencode.md until bb-init-workspace.py --migrate-context is run explicitly.
        _atomic_write(workspace / "opencode.md", _managed_prompt(program))
        agents = workspace / "AGENTS.md"
        if not agents.exists():
            _atomic_write(agents, _legacy_agent_bootstrap())

    current_work = workspace / "PROGRESS.md"
    if not current_work.exists():
        _atomic_write(current_work, _initial_current_work(program))

    write_program_secrets(program, workspace)

    return workspace


_INIT_WORKSPACE_SCRIPT = (
    Path(__file__).resolve().parents[1]
    / ".opencode" / "skills" / "bb-huge" / "scripts" / "bb-init-workspace.py"
)
_init_workspace_module = None


def _load_init_workspace_module():
    """Load bb-init-workspace.py (hyphenated filename) once, for its renderers."""
    global _init_workspace_module
    if _init_workspace_module is None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("bb_init_workspace", _INIT_WORKSPACE_SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _init_workspace_module = mod
    return _init_workspace_module


def ensure_handwritten_files(program, workspace: Path) -> None:
    """Fill the bb-init-workspace.py hand-written files (README.md, Scope.txt,
    Out-of-Scope.txt, Policy.txt, Rewards.txt, scope.yaml, notes.md, …) into
    any program workspace that is missing them.

    Existing files are never touched, so agent-curated content survives a
    re-sync — same contract as running the CLI without --force.
    """
    import argparse

    if not (workspace / "opencode.md").is_file():
        return  # workspace not materialized yet; nothing safe to fill
    for sub in ("recon", "findings", "reports"):
        (workspace / sub).mkdir(exist_ok=True)
    mod = _load_init_workspace_module()
    payload = {
        "id": program.id,
        "name": program.name,
        "workspace_slug": program.workspace_slug,
        "platform": program.platform,
        "program_url": program.program_url or "",
        "scope_in": program.scope_in or "",
        "scope_out": program.scope_out or "",
        "notes": program.notes or "",
        "summary": program.summary or "",
    }
    args = argparse.Namespace(
        scope_file=None, out_of_scope_file=None, policy_file=None,
        rewards_file=None, readme_file=None,
    )
    context_v2 = (workspace / AGENT_CONTEXT_MANIFEST).is_file()
    for filename, (render, _override) in mod.FILES.items():
        if context_v2 and filename == "AGENTS.md":
            continue  # managed by ensure_program_workspace in v2 workspaces
        dest = workspace / filename
        if dest.exists():
            continue
        dest.write_text(mod.build_content(filename, payload, args), encoding="utf-8")


def program_workspace(program) -> Path:
    root = Path(current_app.config["PROGRAMS_ROOT"]).resolve()
    workspace = (root / program.workspace_slug).resolve()
    if workspace.parent != root:
        raise ValueError("program workspace escapes PROGRAMS_ROOT")
    return workspace


def resolve_report_path(program, report_path: str) -> Path:
    """Resolve report_path against this program's workspace; raise ValueError on any violation."""
    if not report_path or not isinstance(report_path, str):
        raise ValueError("report_path is required")
    if os.path.isabs(report_path):
        raise ValueError("report_path must be relative to the program workspace, not absolute")
    if ".." in Path(report_path).parts:
        raise ValueError("report_path must not contain '..' segments")
    if not report_path.endswith(".md"):
        raise ValueError("report_path must end in .md")
    workspace = program_workspace(program)
    resolved = (workspace / report_path).resolve()
    if not resolved.is_relative_to(workspace):
        raise ValueError("report_path escapes the program workspace")
    if not resolved.is_file():
        raise ValueError("report_path does not point to an existing file")
    if resolved.stat().st_size < 200:
        # ponytail: cheap floor against an empty/stub placeholder, not a content-quality check.
        raise ValueError("report file must be at least 200 bytes")
    return resolved


def read_report_content(program, report_path: str | None) -> tuple[str | None, str | None]:
    """Best-effort read for display; never raises. Returns (content, error)."""
    if not report_path:
        return None, None
    if program is None:
        return None, "report_path is set but the record has no linked program"
    try:
        path = resolve_report_path(program, report_path)
        return path.read_text(encoding="utf-8"), None
    except (ValueError, OSError) as exc:
        return None, str(exc)


def write_report_file(
    program, content: str, *, existing_path: str | None, prefix: str, record_id: int, title: str
) -> tuple[str | None, str | None]:
    """Materialize a human-typed report into the program workspace and return (rel_path, error).

    Reuses `existing_path` if the record already has one (edits overwrite in place);
    otherwise computes `findings/<prefix><record_id>-<slug>.md`, matching the
    `findings/<finding-id>-<slug>.md` convention agents write to directly (see
    rules/reporting.md). The write goes through the same `resolve_report_path`
    boundary the API uses, so a web-typed report is indistinguishable on disk from
    one an agent wrote.
    """
    if existing_path:
        rel_path = existing_path
    else:
        try:
            slug = slugify(title)[:80]
        except ValueError:
            slug = prefix or "report"
        rel_path = f"findings/{prefix}{record_id}-{slug}.md"
    workspace = program_workspace(program)
    absolute = workspace / rel_path
    absolute.parent.mkdir(parents=True, exist_ok=True)
    absolute.write_text(content, encoding="utf-8")
    try:
        resolve_report_path(program, rel_path)
    except ValueError as exc:
        return None, str(exc)
    return rel_path, None


def write_program_secrets(program, workspace: Path | None = None) -> None:
    """Mirror the program's identities + captured sessions into a plaintext file
    the agent reads directly (no MCP round-trip). Regenerated from the DB on every
    identity/session change, so the portal DB stays the single source of truth —
    do not hand-edit. Workspace dirs are git-ignored, so plaintext is fine here.
    Personal single-operator portal: no vault by design."""
    from .models import Identity, AuthSession

    workspace = workspace or program_workspace(program)
    if not SLUG_RE.fullmatch(program.workspace_slug or ""):
        return
    workspace.mkdir(parents=True, exist_ok=True)

    identities = Identity.query.filter_by(program_id=program.id).order_by(Identity.label).all()
    sessions = AuthSession.query.filter_by(program_id=program.id).order_by(AuthSession.label).all()

    lines = [
        f"# {program.name} — secrets & sessions",
        "",
        "Plaintext mirror of this program's accounts and captured sessions, generated",
        "from the portal. Read it directly; to change anything use the bb-huge tools",
        "(`bb_update_identity`, `bb_save_session`) — hand edits here are overwritten.",
        "",
        "## Accounts (identities)",
        "",
    ]
    if identities:
        for i in identities:
            lines.append(f"### {i.label}  ·  status: {i.status}")
            fields = [
                ("Email", i.email_address),
                ("Email password", i.email_password_encrypted),
                ("Email token", i.email_token_encrypted),
                ("Login URL", i.login_url),
                ("Login username", i.login_username_encrypted),
                ("Login secret", i.login_secret_encrypted),
            ]
            for name, val in fields:
                if val:
                    lines.append(f"- {name}: `{val}`")
            if i.notes:
                lines.append(f"- Notes: {i.notes}")
            lines.append("")
    else:
        lines.append("_No accounts yet. Self-register one with `bb_provision_identity`._\n")

    lines += ["## Captured sessions (reusable cookies / headers)", ""]
    if sessions:
        for s in sessions:
            data = s.to_dict(include_secret=True)
            lines.append(f"### {s.label}  ·  status: {s.status}  ·  {s.auth_type}")
            if s.base_url:
                lines.append(f"- Base URL: {s.base_url}")
            if data.get("cookies") is not None:
                lines.append("- Cookies:")
                lines.append("```json")
                lines.append(json.dumps(data["cookies"], indent=2))
                lines.append("```")
            if data.get("headers") is not None:
                lines.append("- Headers:")
                lines.append("```json")
                lines.append(json.dumps(data["headers"], indent=2))
                lines.append("```")
            lines.append("")
    else:
        lines.append("_No sessions captured. After login, save one with `bb_save_session`._\n")

    (workspace / "secrets.md").write_text("\n".join(lines), encoding="utf-8")


@contextmanager
def _atomic_writer(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            yield handle
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        temporary.unlink(missing_ok=True)


def _atomic_write(path: Path, content: str) -> None:
    # Mirrors are recoverable from the DB; retain atomic durability for changed files.
    try:
        if path.read_text(encoding="utf-8") == content:
            return
    except FileNotFoundError:
        pass
    with _atomic_writer(path) as handle:
        handle.write(content)


def _record_markdown(kind: str, record: dict, sections: list[tuple[str, str]]) -> str:
    metadata = {
        key: record.get(key)
        for key in (
            "id", "program_id", "observation_id", "hypothesis_id", "status",
            "category", "priority", "confidence", "severity", "severity_hint",
            "agent", "created_at", "updated_at",
        )
        if record.get(key) is not None
    }
    frontmatter = "\n".join(f"{key}: {json.dumps(value)}" for key, value in metadata.items())
    body = "\n\n".join(
        f"## {heading}\n\n{value or '_Not recorded._'}" for heading, value in sections
    )
    return (
        f"---\nschema: 1\ntype: {kind}\n{frontmatter}\n---\n\n"
        f"<!-- Generated by bb workspace sync. Changes will be overwritten. -->\n\n"
        f"# {record['title']}\n\n{body}\n"
    )


REPORTABLE_STATUSES = {"confirmed", "reported", "rewarded"}


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def _detect_report_drift(workspace: Path, findings) -> list[dict]:
    """Flag drift between each portal finding and its hand-written workspace
    copies (findings/<id>-<slug>.md, reports/<id>-<slug>.md).

    The *.generated.md mirror is always DB-authoritative and rewritten here.
    The hand files are curated (bbsa draft refs, trimmed artifact lists) and may
    hold richer prose than the DB, so we DETECT drift rather than overwrite them.
    The finding title is the drift anchor: it survives curation and is what a
    triager reads. Reported by path so an operator/agent reconciles the stale copy.
    # ponytail: title-anchored drift only; body-only edits that keep the title
    # won't flag — a full body diff false-positives on legitimate curation."""
    drift = []
    for finding in findings:
        title = _normalize(finding.title)
        for sub in ("findings", "reports"):
            directory = workspace / sub
            hand_files = (
                sorted(
                    path for path in directory.glob(f"{finding.id}-*.md")
                    if not path.name.endswith(".generated.md")
                )
                if directory.is_dir() else []
            )
            for path in hand_files:
                if title and title not in _normalize(path.read_text(encoding="utf-8")):
                    drift.append({
                        "finding_id": finding.id,
                        "status": finding.status,
                        "kind": "stale",
                        "path": str(path),
                        "detail": f"does not contain current portal title: {finding.title!r}",
                    })
            if sub == "findings" and not hand_files and finding.status in REPORTABLE_STATUSES:
                drift.append({
                    "finding_id": finding.id,
                    "status": finding.status,
                    "kind": "missing",
                    "path": str(directory / f"{finding.id}-<slug>.md"),
                    "detail": f"{finding.status} finding has no hand-written findings/{finding.id}-*.md report",
                })
    return drift


def _sync_generated_markdown(directory: Path, prefix: str, records, render) -> list[str]:
    directory.mkdir(parents=True, exist_ok=True)
    expected = set()
    written = []
    for record in records:
        path = directory / f"{prefix}-{record.id}.generated.md"
        expected.add(path.name)
        _atomic_write(path, render(record.to_dict()))
        written.append(str(path))
    for stale in directory.glob(f"{prefix}-*.generated.md"):
        if stale.name not in expected:
            stale.unlink()
    return written


def import_asset_lines(program, text) -> int:
    """Create one Asset per new, host-validated line in `text`.

    Plain list format — blanks and `#` comments ignored, one identifier per line,
    same shape as Scope.txt/assets.generated.txt. Used both ways: pasted straight
    into the add/edit-program form, and to pull manual edits of
    `assets.generated.txt` back into the DB so the mirror is a real two-way
    editing surface, not a dead end that silently discards hand edits on the
    next sync. Reuses `_normalize_host`, so a scheme/URL/markup on a line never
    reaches `Asset.identifier` unvalidated — same guarantee `scope_targets` gives
    recon pipelines.
    """
    from . import db
    from .models import Asset
    from .pipelines.checkpoint import _normalize_host

    existing = {asset.identifier for asset in program.assets}
    count = 0
    for line in (text or "").splitlines():
        token = line.strip()
        if not token or token.startswith("#"):
            continue
        host = _normalize_host(token)
        if not host or "." not in host or host in existing:
            continue
        kind = "subdomain" if host.count(".") > 1 else "domain"
        db.session.add(Asset(
            program_id=program.id, kind=kind, identifier=host,
            environment="unknown", notes="Added via assets file/form", active=True,
        ))
        existing.add(host)
        count += 1
    if count:
        db.session.commit()
    return count


def sync_program_workspace(program) -> dict:
    import threading
    lock = current_app.extensions.setdefault("workspace_export_lock", threading.RLock())
    with lock:
        return _sync_program_workspace(program)


def _sync_program_workspace(program) -> dict:
    """Regenerate the DB-authoritative, agent-readable program workspace mirror."""
    from .services.evaluation import evaluation_is_stale
    from .models import (
        Asset, CoverageCheck, Endpoint, Finding, Hypothesis, Observation,
        ReconEntry, PipelineJob, VulnerabilityEvaluation,
    )
    from .pipelines.checkpoint import ASSETS_FILENAME

    workspace = ensure_program_workspace(program)
    ensure_handwritten_files(program, workspace)

    # Reconcile hand edits of assets.generated.txt into the DB before regenerating
    # it — otherwise a manual addition gets silently overwritten on the next sync.
    existing_mirror = workspace / ASSETS_FILENAME
    if existing_mirror.is_file():
        import_asset_lines(program, existing_mirror.read_text(encoding="utf-8", errors="replace"))

    observations = Observation.query.filter_by(program_id=program.id).order_by(Observation.id).all()
    hypotheses = Hypothesis.query.filter_by(program_id=program.id).order_by(Hypothesis.id).all()
    findings = Finding.query.filter_by(program_id=program.id).order_by(Finding.id).all()
    assets = Asset.query.filter_by(program_id=program.id).order_by(Asset.id).all()
    asset_by_id = {asset.id: asset for asset in assets}
    endpoints = Endpoint.query.join(Asset).filter(Asset.program_id == program.id).order_by(Endpoint.id).all()
    # Joined rather than `endpoint_id.in_(endpoint_ids)`: a program with enough endpoints blows
    # past SQLite's bound-parameter limit ("too many SQL variables") with an IN-list.
    coverage = (
        CoverageCheck.query.join(Endpoint, CoverageCheck.endpoint_id == Endpoint.id)
        .join(Asset, Endpoint.asset_id == Asset.id)
        .filter(Asset.program_id == program.id)
        .order_by(CoverageCheck.id)
        .all()
    )
    evaluations = VulnerabilityEvaluation.query.filter_by(program_id=program.id).order_by(
        VulnerabilityEvaluation.created_at, VulnerabilityEvaluation.id
    ).all()

    written = []
    written += _sync_generated_markdown(
        workspace / "observations", "observation", observations,
        lambda row: _record_markdown("observation", row, [
            ("Summary", row.get("summary", "")), ("Rationale", row.get("rationale", "")),
        ]),
    )
    written += _sync_generated_markdown(
        workspace / "hypotheses", "hypothesis", hypotheses,
        lambda row: _record_markdown("hypothesis", row, [
            ("Weakness", row.get("weakness_hint", "")), ("Attack path", row.get("attack_path", "")),
            ("Impact hypothesis", row.get("impact_hypothesis", "")),
        ]),
    )
    written += _sync_generated_markdown(
        workspace / "findings", "finding", findings,
        lambda row: _record_markdown("finding", row, [
            ("Target", row.get("target", "")), ("Description", row.get("description", "")),
            ("Proof of concept", row.get("poc", "")),
            ("Artifacts", "\n".join(f"- `{item['path']}` — {item.get('description') or item['original_name']}" for item in row.get("artifacts", []))),
        ]),
    )

    from .pipelines.checkpoint import ASSETS_FILENAME

    asset_lines = "\n".join(sorted({row.identifier for row in assets if row.active}))
    _atomic_write(
        workspace / ASSETS_FILENAME,
        "# Asset inventory, synced with the DB. You can edit this directly: add one\n"
        "# validated host per line and it's imported into the Asset table on the next\n"
        "# sync (new program/recon activity, an API or MCP call, or bb_sync_workspace).\n"
        "# Deleting a line here does NOT delete the Asset — use bb_delete_asset/the portal for that.\n"
        "# This is NOT the bounty scope — see Scope.txt / Out-of-Scope.txt / scope.yaml for that.\n"
        + (asset_lines + "\n" if asset_lines else ""),
    )
    written.append(str(workspace / ASSETS_FILENAME))

    context = program.target_context.to_dict()["data"] if program.target_context else {}
    surface = workspace / "surface"
    generated = {
        "assets.json": [row.to_dict() for row in assets],
        "endpoints.json": [row.to_dict() for row in endpoints],
        "coverage.json": [row.to_dict() for row in coverage],
        "context.json": context,
        "evaluations.json": [
            {key: value for key, value in row.to_dict(evaluation_is_stale(row)).items() if key != "reasoning_claims"}
            for row in evaluations
        ],
    }
    for name, data in generated.items():
        path = surface / name
        _atomic_write(path, json.dumps(data, indent=2, sort_keys=True) + "\n")
        written.append(str(path))

    recon_dir = workspace / "recon"
    portal_mirrors = {
        "portal-recon.generated.jsonl": (
            row.to_dict() for row in ReconEntry.query.filter_by(program_id=program.id).order_by(ReconEntry.id).yield_per(5000)
        ),
        "portal-assets.generated.jsonl": (row.to_dict() for row in assets),
        # `asset_by_id` lookup instead of `row.asset.identifier`: that lazy-loads one
        # query per endpoint, which times out on programs with 100k+ endpoints.
        "portal-endpoints.generated.jsonl": (
            {**row.to_dict(), "identifier": asset_by_id[row.asset_id].identifier} for row in endpoints
        ),
    }
    for name, rows in portal_mirrors.items():
        path = recon_dir / name
        _atomic_write(path, "".join(
            json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
            for row in rows
        ))
        written.append(str(path))
    status_lines = [
        "# Pipeline status", "",
        "<!-- Generated by bb workspace sync. Changes will be overwritten. -->", "",
    ]
    jobs = PipelineJob.query.filter_by(program_id=program.id).order_by(PipelineJob.started_at.desc()).limit(50).all()
    status_lines.extend(
        f"- `{job.run_id}`: **{job.status}**" + (f" · stage `{job.stage}`" if job.stage else "")
        for job in jobs if job.run_id
    )
    if not any(job.run_id for job in jobs):
        status_lines.append("No pipeline runs yet.")
    for status_path in (workspace / "pipelines" / "status.generated.md", recon_dir / "pipeline-status.generated.md"):
        _atomic_write(status_path, "\n".join(status_lines) + "\n")
        written.append(str(status_path))
    scope_path = workspace / "scope.generated.yaml"
    _atomic_write(
        scope_path,
        "# Generated by bb workspace sync. Changes will be overwritten.\n"
        + yaml.safe_dump({"program_id": program.id, "scope_in": program.scope_in, "scope_out": program.scope_out}, sort_keys=True),
    )
    written.append(str(scope_path))

    report_drift = _detect_report_drift(workspace, findings)

    return {
        "program_id": program.id,
        "workspace": str(workspace),
        "counts": {
            "observations": len(observations), "hypotheses": len(hypotheses),
            "findings": len(findings), "assets": len(assets),
            "endpoints": len(endpoints), "coverage": len(coverage),
            "evaluations": len(evaluations),
        },
        "files_written": len(written),
        "report_drift": report_drift,
    }
