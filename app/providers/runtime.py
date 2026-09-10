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
from pathlib import Path
from shutil import which

from .instructions import hunt_instructions, field_role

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


def device_auth_present() -> bool:
    """True when the Claude Code CLI on this device is authenticated — no API key
    needed. Covers running inside Claude Code (env markers) and a stored CLI
    credentials file. This is the common local path for the operator."""
    if os.environ.get("CLAUDECODE") or os.environ.get("CLAUDE_CODE_ENTRYPOINT"):
        return True
    if which("claude") and (Path.home() / ".claude" / ".credentials.json").exists():
        return True
    return False


def auth_available() -> bool:
    """Either an API key in env OR device (Claude Code CLI) auth is enough."""
    return api_key_present() or device_auth_present()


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
    model: str | None = None,
) -> dict:
    """Assemble the SDK run options for one program's hunt. Pure — no network, no
    SDK import. `program` is a Program.to_dict() (or any dict with those keys).

    `model` is optional (LLMOps cost tuning): leave None to use the CLI/device
    default, or set e.g. 'claude-sonnet-5' for cheaper breadth hunts."""
    role = field_role(program.get("field"))
    append = hunt_instructions(
        field=role,
        tech_stack=program.get("tech_stack"),
        backend=backend,
        platform=program.get("platform"),
    )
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
        # exclude_dynamic_sections keeps the system prompt identical across runs/
        # machines so the big claude_code prefix is prompt-cached (LLMOps: pay the
        # full prefix once). Context is managed by the SDK's native auto-compaction,
        # NOT by a spend cap — see documentations/system/06 & 13.
        "systemPrompt": {
            "type": "preset", "preset": "claude_code", "append": append,
            "exclude_dynamic_sections": True,
        },
        "settingSources": ["project", "user"],
        "mcpServers": {"bb-huge": server},
        "allowedTools": [
            "mcp__bb-huge__*",
            "Read", "Grep", "Glob", "Bash", "WebFetch", "WebSearch", "Agent", "Skill",
        ],
        "permissionMode": "acceptEdits",
        "field": role,
    }
    # No cost cap by default (token/context management + prompt caching + LLMOps
    # observability handle efficiency). A budget is an OPTIONAL operator guardrail.
    if budget_usd is not None:
        options["maxBudgetUsd"] = budget_usd
    if model:
        options["model"] = model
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
        if not auth_available():
            return False, "no auth available — need Claude Code device auth or an API key"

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


# ── Live run wiring (Claude Agent SDK) ───────────────────────────────────────
# Imports of claude_agent_sdk are LAZY (inside functions) so this module still
# imports where the SDK isn't installed. The scope hook is the in-loop half of
# gap G1: the worker cannot send a request to an out-of-scope host.

import re as _re
from ..scope_guard import check_target

_URL_RE = _re.compile(r"https?://[^\s'\"<>]+")
_TARGET_FIELDS = ("url", "target", "host", "endpoint", "uri", "base_url")


def candidate_targets(tool_name: str, tool_input: dict) -> list[str]:
    """Best-effort extraction of external targets a tool call would reach, for the
    scope hook. Returns raw url/host strings (deduped). Local portal tools
    (mcp__bb-huge__*) are handled by the caller and skipped.
    ponytail: Bash host extraction is URL-regex only — the primary guard is the
    scope allow-list + the agent instruction; upgrade to arg parsing if needed."""
    ti = tool_input or {}
    out: list[str] = []
    for k in _TARGET_FIELDS:
        v = ti.get(k)
        if isinstance(v, str) and v.strip():
            out.append(v.strip())
    if tool_name == "Bash":
        out.extend(_URL_RE.findall(ti.get("command", "") or ""))
    return list(dict.fromkeys(out))


def make_scope_hook(scope_in: str, scope_out: str = "", on_deny=None):
    """Return an async PreToolUse hook that denies any tool call reaching an
    out-of-scope host. Portal (mcp__bb-huge__*) tools are always allowed (local)."""

    async def _hook(input_data, tool_use_id, context):
        tool_name = (input_data or {}).get("tool_name", "") or ""
        tool_input = (input_data or {}).get("tool_input", {}) or {}
        if tool_name.startswith("mcp__bb-huge__"):
            return {}
        for target in candidate_targets(tool_name, tool_input):
            allowed, reason = check_target(target, scope_in, scope_out)
            if not allowed:
                if on_deny:
                    try:
                        on_deny(tool_name, target, reason)
                    except Exception:
                        pass
                return {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": f"scope guard: {reason}",
                    }
                }
        return {}

    return _hook


def to_sdk_options(program: dict, workspace_path: str, *, on_deny=None, **kwargs):
    """Build a claude_agent_sdk.ClaudeAgentOptions from a program (lazy SDK import).
    Wires the scope-guard PreToolUse hook."""
    from claude_agent_sdk import ClaudeAgentOptions, HookMatcher

    base = build_run_options(program, workspace_path, **kwargs)
    scope_hook = make_scope_hook(program.get("scope_in", ""), program.get("scope_out", ""), on_deny=on_deny)
    opts = ClaudeAgentOptions(
        cwd=base["cwd"],
        system_prompt=base["systemPrompt"],
        setting_sources=base["settingSources"],
        mcp_servers=base["mcpServers"],
        allowed_tools=base["allowedTools"],
        permission_mode=base["permissionMode"],
        hooks={"PreToolUse": [HookMatcher(hooks=[scope_hook])]},
    )
    if base.get("maxBudgetUsd") is not None:  # optional guardrail only
        opts.max_budget_usd = base["maxBudgetUsd"]
    if base.get("model"):
        opts.model = base["model"]
    if base.get("resume"):
        opts.resume = base["resume"]
    return opts


async def run_hunt(program: dict, workspace_path: str, prompt: str, on_event, **kwargs):
    """Run one autonomous hunt turn-set, forwarding each SDK message to `on_event`
    (a callable taking a {type, subtype?, payload} dict — wire it to the portal
    event API). Returns a summary. Requires the SDK + device/API auth."""
    from claude_agent_sdk import (
        query, AssistantMessage, ResultMessage, SystemMessage, TextBlock, ToolUseBlock,
    )
    try:
        from claude_agent_sdk import RateLimitEvent
    except Exception:  # older SDKs
        RateLimitEvent = ()

    def _deny(tool_name, target, reason):
        on_event({"type": "scope_denied", "subtype": tool_name, "payload": {"target": target, "reason": reason}})

    options = to_sdk_options(program, workspace_path, on_deny=_deny, **kwargs)
    summary = {"session_id": None, "cost": 0.0, "turns": 0, "subtype": None, "tokens": 0}

    async for message in query(prompt=prompt, options=options):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    on_event({"type": "assistant", "payload": {"text": block.text}})
                elif isinstance(block, ToolUseBlock):
                    on_event({"type": "tool_call", "subtype": block.name, "payload": {"input": block.input}})
        elif isinstance(message, ResultMessage):
            usage = getattr(message, "usage", None) or {}
            tokens = _sum_usage_tokens(usage)
            summary.update(
                session_id=message.session_id,
                cost=message.total_cost_usd or 0.0,
                turns=getattr(message, "num_turns", 0),
                subtype=message.subtype,
                tokens=tokens,
            )
            on_event({"type": "result", "subtype": message.subtype,
                      "payload": {"cost": message.total_cost_usd, "turns": getattr(message, "num_turns", 0),
                                  "tokens": tokens}})
        elif RateLimitEvent and isinstance(message, RateLimitEvent):
            info = getattr(message, "rate_limit_info", None)
            on_event({"type": "rate_limit", "payload": {
                "status": getattr(info, "status", None),
                "window": getattr(info, "rate_limit_type", None),
                "utilization": getattr(info, "utilization", None),
            }})
        elif isinstance(message, SystemMessage):
            _forward_system(message, on_event)
    return summary


# System-event policy (mirrors oh-my-ctf): thinking_tokens becomes a token-meter
# signal (type "thinking"), a small whitelist of subtypes become real entries, and
# everything else (hook_started/hook_response/status ticks, ...) is DROPPED so the
# console isn't flooded with empty "system" lines.
_KEEP_SYSTEM_SUBTYPES = {"init", "compact_boundary", "model_refusal_fallback", "worker_shutting_down"}


def _forward_system(message, on_event) -> None:
    subtype = getattr(message, "subtype", None)
    data = getattr(message, "data", None) or {}
    if subtype == "thinking_tokens":
        # a meter signal, not a transcript line
        on_event({"type": "thinking", "payload": {"tokens": data.get("estimated_tokens", 0)}})
        return
    if subtype in _KEEP_SYSTEM_SUBTYPES:
        on_event({"type": "system", "subtype": subtype, "payload": {}})
    # else: drop (no empty-system spam)


def _sum_usage_tokens(usage: dict) -> int:
    def n(*keys):
        for k in keys:
            v = usage.get(k) if isinstance(usage, dict) else None
            if v is not None:
                return int(v)
        return 0
    return n("input_tokens", "inputTokens") + n("output_tokens", "outputTokens")


def make_portal_sink(program_id: int, post):
    """Return an `on_event` callable for run_hunt that persists each event to the
    portal (POST /programs/<pid>/events) and, on a `result` event, upserts the
    program's agent session (cost + back to idle). `post` is injected as
    (path, json_body)->response so this is testable without HTTP.

    The portal redacts secrets on write; this just forwards {type, subtype, payload}."""

    def on_event(event: dict):
        try:
            post(f"/programs/{program_id}/events", {
                "type": event.get("type", "event"),
                "subtype": event.get("subtype"),
                "payload": event.get("payload") or {},
            })
        except Exception:
            pass  # never let telemetry break the hunt loop
        if event.get("type") == "result":
            payload = event.get("payload") or {}
            body = {"status": "idle"}
            if payload.get("cost") is not None:
                body["total_cost_usd"] = payload["cost"]
            try:
                post(f"/programs/{program_id}/agent-session", body)
            except Exception:
                pass

    return on_event
