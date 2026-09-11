"""Program workspace creation and continuity file contracts."""

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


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
    if link.is_symlink():
        if link.resolve() != target:
            raise RuntimeError(f"{link} points to the wrong target")
    elif link.exists():
        raise RuntimeError(f"{link} exists and is not a symlink")
    else:
        link.symlink_to(Path(os.path.relpath(target, link.parent)), target_is_directory=directory)


def _managed_prompt(program) -> str:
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

## Workflow

- Load the active provider harness (`.claude/`, `.codex/`, or `.opencode/`) and use the `bb-huge` MCP tools with program ID {program.id}.
- The top-level session is the lead orchestrator: route specialist work through
  its harness coordinator registry and orchestration rules instead of doing it inline.
- Claim queued work before delegation and release failed or timed-out claims.
- Read local policy/scope files before active testing. Never expand wildcard scope by assumption.
- Need a target login? Read `secrets.md` in this workspace — it holds every stored account (email/login creds) and captured session (cookies/headers) for this program in plaintext, refreshed by the portal. Save new sessions/creds with `bb_save_session` / `bb_update_identity`; that file is a read mirror (do not hand-edit).
- Keep `.bb-hunt-progress` current after every meaningful attempt.
- Append concise evidence events to `.bb-hunt-progress.jsonl`; never write credentials or unrestricted raw tool output there.
- At session start, run `graphify query "<program and task>" --graph graphify-out/graph.json`, then open only the relevant notes it cites.
- Put evidence-backed durable knowledge in `memory/`; if it changes, run `memory/rebuild.sh` and a targeted `graphify query` to verify retrieval.
- Record the query, notes used or added, and graph rebuild result in `.bb-hunt-progress`.
- Check answered Inbox messages for this program at session start. Use `bb_ask_operator` for operator-only decisions and record its returned ID; the call does not block.
- Capture observations first, promote verified hypotheses, and create one evidence-backed finding per report.
- Report submission and external follow-up require operator approval.

Put hand-written program instructions in `CLAUDE.local.md`; this managed file is regenerated from the portal.
"""


def append_continuity_event(workspace: Path, program, event: str, result: str) -> None:
    record = {
        "schema": 1,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "program_id": program.id,
        "session_id": None,
        "agent": "bbhunt",
        "event": event,
        "result": result,
        "evidence_ref": None,
    }
    with (workspace / ".bb-hunt-progress.jsonl").open("a", encoding="utf-8") as ledger:
        ledger.write(json.dumps(record, separators=(",", ":")) + "\n")


def append_console_event(program, event: dict) -> None:
    """Keep the human-readable console transcript beside the program workspace."""
    root = Path(current_app.config["PROGRAMS_ROOT"]).resolve()
    workspace = (root / program.workspace_slug).resolve()
    if workspace.parent != root:
        raise ValueError("program workspace escapes PROGRAMS_ROOT")
    workspace.mkdir(parents=True, exist_ok=True)
    with (workspace / ".bb-console-history.jsonl").open("a", encoding="utf-8") as history:
        history.write(json.dumps(event, separators=(",", ":"), ensure_ascii=False) + "\n")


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
    agents_root = repo_root / ".agents"
    agents_root.mkdir(exist_ok=True)
    _ensure_symlink(workspace / ".claude", harness_root, directory=True)
    codex_root = repo_root / ".codex"
    if codex_root.is_dir():
        _ensure_symlink(workspace / ".codex", codex_root, directory=True)
    opencode_root = repo_root / ".opencode"
    if opencode_root.is_dir():
        _ensure_symlink(workspace / ".opencode", opencode_root, directory=True)
    _ensure_symlink(workspace / ".mcp.json", repo_root / ".mcp.json")
    _ensure_symlink(workspace / "memory", repo_root / "memory", directory=True)
    _ensure_symlink(workspace / "graphify-out", graph_root, directory=True)
    _ensure_symlink(workspace / ".agents", agents_root, directory=True)

    prompt = workspace / "CLAUDE.md"
    temporary = workspace / ".CLAUDE.md.tmp"
    temporary.write_text(_managed_prompt(program), encoding="utf-8")
    temporary.replace(prompt)

    progress = workspace / ".bb-hunt-progress"
    ledger = workspace / ".bb-hunt-progress.jsonl"
    initialized = not progress.exists()
    if initialized:
        progress.write_text(
            f"""# {program.name} — progress

Status: ready
Program ID: {program.id}
Session ID: none
Updated at: {datetime.now(timezone.utc).isoformat()}

## Objective

## Active scope
{program.scope_in or "Scope not recorded — do not test."}

## Current hypothesis

## Evidence
-

## Attempts
-

## Dead ends (do not retry)
-

## Memory and Graph
- Query:
- Notes used:
- Notes added:
- Graph updated:

## Inbox
- Pending message IDs:
- Answers applied:

## Next action
Load the program brief and local policy files.
""",
            encoding="utf-8",
        )
    ledger.touch(exist_ok=True)

    # Per-program goal stack (the autonomy brain reads these at session start and
    # advances the short-term list one item at a time). Written only if absent, so
    # operator/agent edits are never clobbered. See
    # documentations/system/06-goals-and-prompts.md.
    _write_if_absent(
        workspace / "long-term-goal.md",
        f"""# {program.name} — long-term goal

Hunt this program to the agreed depth: every in-scope, high-value surface is tested or explicitly
ruled out, and every confirmed finding reaches a submission-ready report.

## Required behavior
- Stay strictly inside the active scope (below); never submit externally without operator approval.
- Prioritize by expected impact; record why (Observation priority + rationale).
- Reproduce, validate, and minimize before reporting; preserve evidence.

## Completion gates
1. Every `hot` observation is `closed` (with a reason) or `promoted`.
2. Every confirmed finding has a platform-ready report + a draft snapshot.
3. No out-of-scope asset was tested; no un-gated external action occurred.

## Active scope
{program.scope_in or "Scope not recorded — do not test."}

## Non-goals
- Testing outside scope. Fan-out as a substitute for reasoning. Auto-submitting without approval.
""",
    )
    _write_if_absent(
        workspace / "short-term-goals.md",
        f"""# {program.name} — short-term goals

Live continuation checklist. Advance the first incomplete, currently-safe item; prove each with
evidence before checking it. Update after every step.

## In progress — do next
- [ ] Load the program brief + local policy; run one targeted `graphify query`; record it below.

## Pending
- [ ] Bounded recon → assets/endpoints; prioritize the surface (hot/warm/cold + rationale).
- [ ] Promote the highest-priority observation to a hypothesis and test it.

## Current truth
Fresh workspace (Program ID {program.id}). Nothing tested yet.

## Stop conditions
- Rate limit: record next-eligible time; do safe offline work. Never test out of scope.
- Operator-only decision: ask via the Inbox, record the ID, continue independent work.
""",
    )

    write_program_secrets(program, workspace)

    if initialized:
        append_continuity_event(workspace, program, "workspace_initialized", "Workspace continuity files created")
    return workspace


def _program_workspace(program) -> Path:
    root = Path(current_app.config["PROGRAMS_ROOT"]).resolve()
    workspace = (root / program.workspace_slug).resolve()
    if workspace.parent != root:
        raise ValueError("program workspace escapes PROGRAMS_ROOT")
    return workspace


def write_program_secrets(program, workspace: Path | None = None) -> None:
    """Mirror the program's identities + captured sessions into a plaintext file
    the agent reads directly (no MCP round-trip). Regenerated from the DB on every
    identity/session change, so the portal DB stays the single source of truth —
    do not hand-edit. Workspace dirs are git-ignored, so plaintext is fine here.
    Personal single-operator portal: no vault by design."""
    from .models import Identity, AuthSession

    workspace = workspace or _program_workspace(program)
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


def _write_if_absent(path: Path, content: str) -> None:
    """Write a scaffold file only if it doesn't exist, so re-running
    ensure_program_workspace() never clobbers operator/agent edits."""
    if not path.exists():
        path.write_text(content, encoding="utf-8")
