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

- Load the shared harness from `.claude/` and use the `bb-huge` MCP tools with program ID {program.id}.
- Read local policy/scope files before active testing. Never expand wildcard scope by assumption.
- Keep `.bb-hunt-progress` current after every meaningful attempt.
- Append concise evidence events to `.bb-hunt-progress.jsonl`; never write credentials or unrestricted raw tool output there.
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


def ensure_program_workspace(program) -> Path:
    if not SLUG_RE.fullmatch(program.workspace_slug or ""):
        raise ValueError("invalid program workspace_slug")

    programs_root = Path(current_app.config["PROGRAMS_ROOT"]).resolve()
    harness_root = Path(current_app.config["HARNESS_ROOT"]).resolve()
    workspace = (programs_root / program.workspace_slug).resolve()
    if workspace.parent != programs_root:
        raise ValueError("program workspace escapes PROGRAMS_ROOT")

    workspace.mkdir(parents=True, exist_ok=True)
    harness_link = workspace / ".claude"
    if harness_link.is_symlink():
        if harness_link.resolve() != harness_root:
            raise RuntimeError(f"{harness_link} points to the wrong harness")
    elif harness_link.exists():
        raise RuntimeError(f"{harness_link} exists and is not a symlink")
    else:
        harness_link.symlink_to(Path(os.path.relpath(harness_root, workspace)), target_is_directory=True)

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

## Next action
Load the program brief and local policy files.
""",
            encoding="utf-8",
        )
    ledger.touch(exist_ok=True)
    if initialized:
        append_continuity_event(workspace, program, "workspace_initialized", "Workspace continuity files created")
    return workspace
