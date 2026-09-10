"""Autonomous worker runtime — option assembly + preflight (backend-agnostic core).

This module builds the SDK run options for one program's hunt and decides whether
a live run is safe/possible. The actual `query()`/`runStreamed` call is guarded
behind SDK + API-key presence so this layer is fully unit-testable offline and only
touches the network when the operator's environment is configured. See
documentations/system/07-sdk-harness.md and 06-goals-and-prompts.md.

The worker's per-turn scope enforcement lives in app/scope_guard.py (the PreToolUse
hook); memory checkpoint + handoff recording are the Stop/SubagentStop hooks. This
module wires their *configuration*, not their in-loop execution (that's the SDK's).
"""

from __future__ import annotations

import os

from .instructions import hunt_instructions, field_role

DEFAULT_PROGRAM_BUDGET_USD = 25.0
_API_KEY_ENV = ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")


def sdk_available(backend: str = "claude") -> bool:
    """True if the backend's SDK is importable. Never raises."""
    module = {
        "claude": "claude_agent_sdk",
        "codex": "codex_sdk",
        "opencode": "opencode",
    }.get(backend, "claude_agent_sdk")
    try:
        __import__(module)
        return True
    except Exception:
        return False


def api_key_present() -> bool:
    return any(os.environ.get(k) for k in _API_KEY_ENV)


def _global_ceiling() -> float | None:
    raw = os.environ.get("BB_HUGE_GLOBAL_SPEND_CEILING_USD")
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


def build_run_options(
    program: dict,
    workspace_path: str,
    *,
    backend: str = "claude",
    budget_usd: float | None = None,
    resume_session_id: str | None = None,
    mcp_command: list[str] | None = None,
) -> dict:
    """Assemble the SDK run options for one program's hunt. Pure — no network, no
    SDK import. `program` is a Program.to_dict() (or any dict with those keys)."""
    role = field_role(program.get("field"))
    append = hunt_instructions(
        field=role,
        tech_stack=program.get("tech_stack"),
        backend=backend,
        platform=program.get("platform"),
    )
    budget = budget_usd if budget_usd is not None else DEFAULT_PROGRAM_BUDGET_USD

    # The bb-huge MCP server (stdio). BB_HUGE_URL/DEV_KEY are read from env by
    # mcp_server.py; the runtime forwards them so the child process reaches the
    # right portal (see the :5500 vs :5000 port truth in doc 09/12).
    server = {
        "command": (mcp_command or ["python", "mcp_server.py"])[0],
        "args": (mcp_command or ["python", "mcp_server.py"])[1:],
        "env": {
            k: os.environ[k]
            for k in ("BB_HUGE_URL", "DEV_KEY")
            if os.environ.get(k)
        },
    }

    options: dict = {
        "cwd": workspace_path,
        "backend": backend,
        "systemPrompt": {"type": "preset", "preset": "claude_code", "append": append},
        "settingSources": ["project", "user"],
        "mcpServers": {"bb-huge": server},
        "allowedTools": [
            "mcp__bb-huge__*",
            "Read", "Grep", "Glob", "Bash", "WebFetch", "WebSearch", "Agent", "Skill",
        ],
        "permissionMode": "acceptEdits",
        "maxBudgetUsd": budget,
        "field": role,
    }
    if resume_session_id:
        options["resume"] = resume_session_id
    return options


def preflight(
    program: dict,
    *,
    backend: str = "claude",
    running_total_usd: float = 0.0,
    live: bool = True,
) -> tuple[bool, str]:
    """Decide whether a run may start. `live=True` requires the SDK + an API key;
    `live=False` (plan/dry-run) skips those checks. Always checks scope + budget."""
    if not (program.get("scope_in") or "").strip():
        return False, "program has no in-scope entries — refusing to start (scope guard)"

    ceiling = _global_ceiling()
    if ceiling is not None and running_total_usd >= ceiling:
        return False, f"global spend ceiling reached (${running_total_usd:.2f} ≥ ${ceiling:.2f})"

    if live:
        if not sdk_available(backend):
            return False, f"{backend} SDK not installed — cannot start a live run"
        if not api_key_present():
            return False, "no API key in environment — cannot start a live run"

    return True, "ok"


def describe_plan(program: dict, workspace_path: str, **kwargs) -> dict:
    """A safe dry-run: the options that WOULD be used + whether a live run is
    possible now. Never calls the SDK — use this to preview/test without keys."""
    backend = kwargs.get("backend", "claude")
    options = build_run_options(program, workspace_path, **kwargs)
    ok, reason = preflight(program, backend=backend, live=True)
    return {
        "runnable_live": ok,
        "reason": reason,
        "backend": backend,
        "options": options,
    }
