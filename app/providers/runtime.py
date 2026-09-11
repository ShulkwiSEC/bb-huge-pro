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

import ipaddress
import os
import time
from collections import defaultdict, deque
from contextlib import suppress
from pathlib import Path
from shutil import which
from urllib.parse import urlparse

from .instructions import hunt_instructions, field_role, skill_names

_API_KEY_ENV = ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")


def sdk_available(backend: str = "claude") -> bool:
    """True if the backend's SDK is importable. Never raises."""
    if backend == "codex":
        from .codex import available
        return available()
    if backend == "opencode":
        from .opencode import available
        return available()
    module = "claude_agent_sdk"
    try:
        __import__(module)
        return True
    except Exception:
        return False


def api_key_present(backend: str = "claude") -> bool:
    names = {
        "claude": _API_KEY_ENV,
        "codex": ("OPENAI_API_KEY",),
        "opencode": ("OPENCODE_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"),
    }.get(backend, ())
    return any(os.environ.get(k) for k in names)


def device_auth_present() -> bool:
    """True when the Claude Code CLI on this device is authenticated — no API key
    needed. Covers running inside Claude Code (env markers) and a stored CLI
    credentials file. This is the common local path for the operator."""
    if os.environ.get("CLAUDECODE") or os.environ.get("CLAUDE_CODE_ENTRYPOINT"):
        return True
    if which("claude") and (Path.home() / ".claude" / ".credentials.json").exists():
        return True
    return False


def auth_available(backend: str = "claude") -> bool:
    """Either an API key in env OR device (Claude Code CLI) auth is enough."""
    if backend == "claude":
        return api_key_present(backend) or device_auth_present()
    if backend == "codex":
        return api_key_present(backend) or (Path.home() / ".codex" / "auth.json").is_file()
    if backend == "opencode":
        return api_key_present(backend) or (Path.home() / ".local/share/opencode/auth.json").is_file()
    return False


def _global_ceiling() -> float | None:
    raw = os.environ.get("BB_HUGE_GLOBAL_SPEND_CEILING_USD")
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


def default_budget_usd() -> float | None:
    """Optional operator-selected cap; no provider gets an arbitrary default."""
    raw = os.environ.get("BB_HUGE_DEFAULT_HUNT_BUDGET_USD")
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def build_run_options(
    program: dict,
    workspace_path: str,
    *,
    backend: str = "claude",
    budget_usd: float | None = None,
    max_turns: int | None = None,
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
        program=program,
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
        # The worker runs on a dedicated project machine. Scope/policy enforcement
        # stays in PreToolUse below; local filesystem and shell work need no prompt.
        "permissionMode": "bypassPermissions",
        "field": role,
        "skills": skill_names(role, program.get("tech_stack"), program.get("platform")),
    }
    options["maxBudgetUsd"] = budget_usd if budget_usd is not None else default_budget_usd()
    options["maxTurns"] = max_turns or _positive_env_int("BB_HUGE_MAX_TURNS", 100)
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
        if not auth_available(backend):
            return False, f"no {backend} authentication available"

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


def _positive_env_int(name: str, default: int) -> int:
    try:
        value = int(os.environ.get(name, default))
    except ValueError:
        return default
    return value if value > 0 else default


class RequestLimiter:
    """Per-hunt request budget and per-target rolling-minute limiter."""

    def __init__(self, max_requests=None, per_target_per_minute=None, clock=None):
        self.max_requests = max_requests or _positive_env_int("BB_HUGE_REQUEST_BUDGET", 1000)
        self.per_target_per_minute = per_target_per_minute or _positive_env_int(
            "BB_HUGE_REQUESTS_PER_TARGET_PER_MINUTE", 60
        )
        self.clock = clock or time.monotonic
        self.total = 0
        self.by_target = defaultdict(deque)

    def consume(self, targets: list[str]) -> tuple[bool, str]:
        hosts = list(dict.fromkeys(_target_host(target) for target in targets if _target_host(target)))
        if not hosts:
            return True, "ok"
        if self.total >= self.max_requests:
            return False, f"per-program request budget reached ({self.max_requests})"
        now = self.clock()
        for host in hosts:
            recent = self.by_target[host]
            while recent and recent[0] <= now - 60:
                recent.popleft()
            if len(recent) >= self.per_target_per_minute:
                return False, f"per-target rate limit reached for {host} ({self.per_target_per_minute}/minute)"
        self.total += 1
        for host in hosts:
            self.by_target[host].append(now)
        return True, "ok"


def _target_host(target: str) -> str:
    parsed = urlparse(target if "://" in target else f"//{target}")
    return (parsed.hostname or "").lower()


def _is_loopback(target: str) -> bool:
    host = _target_host(target)
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _is_auth_egress(target: str, approved: str) -> bool:
    """Match operator-approved auth URLs by origin and path prefix, never host alone."""
    candidate = urlparse(target)
    if candidate.scheme not in {"http", "https"} or not candidate.hostname:
        return False
    for raw in (approved or "").splitlines():
        allowed = urlparse(raw.strip())
        allowed_path = (allowed.path or "/").rstrip("/") or "/"
        candidate_path = candidate.path or "/"
        allowed_port = allowed.port or (443 if allowed.scheme == "https" else 80)
        candidate_port = candidate.port or (443 if candidate.scheme == "https" else 80)
        if (
            allowed.scheme in {"http", "https"}
            and candidate.scheme == allowed.scheme
            and candidate.hostname == allowed.hostname
            and candidate_port == allowed_port
            and (allowed_path == "/" or candidate_path == allowed_path or candidate_path.startswith(allowed_path + "/"))
        ):
            return True
    return False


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


def make_scope_hook(scope_in: str, scope_out: str = "", auth_egress: str = "", on_deny=None, request_limiter=None):
    """Return an async PreToolUse hook that denies any tool call reaching an
    out-of-scope host. Portal (mcp__bb-huge__*) tools are always allowed (local)."""

    async def _hook(input_data, tool_use_id, context):
        tool_name = (input_data or {}).get("tool_name", "") or ""
        tool_input = (input_data or {}).get("tool_input", {}) or {}
        command = tool_input.get("command", "") or ""
        def deny(target, reason):
            if on_deny:
                try:
                    on_deny(tool_name, target, reason)
                except Exception:
                    pass
            return _deny_hook(reason)
        if (input_data or {}).get("agent_id") and tool_name in {"Agent", "Task"}:
            return deny("", "recursive helper delegation is not permitted")
        if tool_name == "Bash" and _re.search(r"\bbbsa\s+reports\s+push\b", command, _re.I):
            return deny("", "external report submission requires the operator outside the hunt worker")
        if tool_name == "Bash" and _re.search(r"(?:-X|--request)\s+DELETE\b", command, _re.I):
            return deny("", "destructive HTTP DELETE is not permitted by the hunt safety policy")
        provider_secrets = [
            os.environ.get(name) for name in (*_API_KEY_ENV, "ACCOUNT_TOKEN", "HACKERONE_API_TOKEN")
            if os.environ.get(name) and len(os.environ[name]) >= 8
        ]
        if tool_name in {"Bash", "WebFetch"} and any(secret in str(tool_input) for secret in provider_secrets):
            return deny("", "provider/platform credential leakage into a target request is not permitted")
        if tool_name.startswith("mcp__bb-huge__"):
            return {}
        targets = candidate_targets(tool_name, tool_input)
        for target in targets:
            if _is_loopback(target) or _is_auth_egress(target, auth_egress):
                continue
            allowed, reason = check_target(target, scope_in, scope_out)
            if not allowed:
                return deny(target, f"scope guard: {reason}")
        if request_limiter:
            allowed, reason = request_limiter.consume(targets)
            if not allowed:
                return deny(targets[0] if targets else "", reason)
        return {}

    return _hook


def _deny_hook(reason: str) -> dict:
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": f"safety envelope: {reason}",
    }}


def _request_method(tool_name: str, tool_input: dict) -> str:
    if tool_input.get("method"):
        return str(tool_input["method"]).upper()
    if tool_name == "WebFetch":
        return "GET"
    match = _re.search(r"(?:-X|--request)\s+([A-Za-z]+)", tool_input.get("command", ""))
    return match.group(1).upper() if match else "GET"


def make_post_tool_hook(on_event):
    async def _hook(input_data, tool_use_id, context):
        tool_name = (input_data or {}).get("tool_name", "")
        tool_input = (input_data or {}).get("tool_input", {}) or {}
        response = (input_data or {}).get("tool_response")
        for target in candidate_targets(tool_name, tool_input):
            on_event({"type": "request_audit", "subtype": tool_name, "payload": {
                "method": _request_method(tool_name, tool_input),
                "host": _target_host(target),
                "status": response.get("status") if isinstance(response, dict) else None,
            }})
        return {}
    return _hook


def make_stop_hook(on_event):
    async def _hook(input_data, tool_use_id, context):
        active = bool((input_data or {}).get("stop_hook_active"))
        on_event({"type": "system", "subtype": "memory_checkpoint", "payload": {"requested": not active}})
        if not active:
            return {"decision": "block", "reason": "Run the mandatory memory checkpoint, rebuild and verify retrieval, or record 'Notes added: none', then stop again."}
        return {}
    return _hook


def make_subagent_stop_hook(on_event):
    async def _hook(input_data, tool_use_id, context):
        data = input_data or {}
        on_event({"type": "task_activity", "subtype": data.get("agent_type"), "payload": {
            "agent_id": data.get("agent_id"), "status": "completed",
            "transcript_path": data.get("agent_transcript_path"),
        }})
        if not data.get("stop_hook_active"):
            on_event({"type": "task_activity", "subtype": "handoff_rejected", "payload": {
                "agent_id": data.get("agent_id"), "reason": "missing evidence-backed handoff",
            }})
            return {"decision": "block", "reason": "Return the required evidence-backed specialist handoff before stopping."}
        return {}
    return _hook


def make_subagent_start_hook(on_event):
    async def _hook(input_data, tool_use_id, context):
        data = input_data or {}
        on_event({"type": "task_activity", "subtype": data.get("agent_type"), "payload": {
            "agent_id": data.get("agent_id"), "status": "started",
        }})
        return {}
    return _hook


def to_sdk_options(program: dict, workspace_path: str, *, on_deny=None, on_event=None, **kwargs):
    """Build a claude_agent_sdk.ClaudeAgentOptions from a program (lazy SDK import).
    Wires the scope-guard PreToolUse hook."""
    from claude_agent_sdk import AgentDefinition, ClaudeAgentOptions, HookMatcher

    base = build_run_options(program, workspace_path, **kwargs)
    emit = on_event or (lambda event: None)
    scope_hook = make_scope_hook(
        program.get("scope_in", ""), program.get("scope_out", ""), program.get("auth_egress", ""), on_deny=on_deny,
        request_limiter=RequestLimiter(),
    )
    opts = ClaudeAgentOptions(
        cwd=base["cwd"],
        system_prompt=base["systemPrompt"],
        setting_sources=base["settingSources"],
        mcp_servers=base["mcpServers"],
        allowed_tools=base["allowedTools"],
        permission_mode=base["permissionMode"],
        skills=base["skills"],
        agents=_agent_definitions(AgentDefinition),
        hooks={
            "PreToolUse": [HookMatcher(hooks=[scope_hook])],
            "PostToolUse": [HookMatcher(hooks=[make_post_tool_hook(emit)])],
            "Stop": [HookMatcher(hooks=[make_stop_hook(emit)])],
            "SubagentStart": [HookMatcher(hooks=[make_subagent_start_hook(emit)])],
            "SubagentStop": [HookMatcher(hooks=[make_subagent_stop_hook(emit)])],
        },
    )
    if base.get("maxBudgetUsd") is not None:  # optional guardrail only
        opts.max_budget_usd = base["maxBudgetUsd"]
    opts.max_turns = base["maxTurns"]
    if base.get("model"):
        opts.model = base["model"]
    if base.get("resume"):
        opts.resume = base["resume"]
    return opts


def _agent_definitions(agent_definition):
    """Load the existing validated coordinator registry into native SDK agents."""
    import json

    root = Path(__file__).resolve().parents[2] / ".claude"
    try:
        registered = set(json.loads((root / "coordinators.json").read_text())["coordinators"])
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    definitions = {}
    for path in (root / "agents").glob("*.md"):
        try:
            _, frontmatter, prompt = path.read_text().split("---", 2)
        except (OSError, ValueError):
            continue
        fields = dict(
            line.split(":", 1) for line in frontmatter.splitlines() if ":" in line
        )
        name = fields.get("name", "").strip()
        if name not in registered:
            continue
        tools = [tool.strip() for tool in fields.get("tools", "").split(",") if tool.strip()]
        definitions[name] = agent_definition(
            description=fields.get("description", "").strip(), prompt=prompt.strip(),
            tools=tools or None, memory=fields.get("memory", "").strip() or None,
        )
    return definitions


def _handle_sdk_message(message, types, on_event, summary):
    (AssistantMessage, ResultMessage, SystemMessage, TextBlock, ToolUseBlock,
     RateLimitEvent, UserMessage, ToolResultBlock) = types
    if isinstance(message, AssistantMessage):
        for block in message.content:
            if isinstance(block, TextBlock):
                on_event({"type": "assistant", "payload": {
                    "text": block.text, "agent_id": getattr(message, "parent_tool_use_id", None),
                    "model": getattr(message, "model", None),
                }})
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
                              "tokens": tokens, "duration_ms": getattr(message, "duration_ms", None),
                              "is_error": getattr(message, "is_error", False),
                              "record_key": getattr(message, "uuid", None)}})
    elif isinstance(message, UserMessage):
        for block in message.content if isinstance(message.content, list) else []:
            if isinstance(block, ToolResultBlock):
                on_event({"type": "tool_result", "subtype": "error" if block.is_error else "success",
                          "payload": {"tool_use_id": block.tool_use_id, "text": str(block.content or "")}})
    elif RateLimitEvent and isinstance(message, RateLimitEvent):
        info = getattr(message, "rate_limit_info", None)
        on_event({"type": "rate_limit", "payload": {
            "status": getattr(info, "status", None),
            "window": getattr(info, "rate_limit_type", None),
            "utilization": getattr(info, "utilization", None),
            "resets_at": getattr(info, "resets_at", None),
        }})
    elif isinstance(message, SystemMessage):
        _forward_system(message, on_event)


async def _run_steerable(client, prompt, next_operator_message, handle_message, on_event,
                         next_driving_prompt=None):
    """Run turns until idle; an operator message interrupts the current turn and
    becomes the next query. The callback blocks until the next durable message.
    When the session goes idle, `next_driving_prompt` (if given) is consulted: a
    returned prompt re-queries the SAME session (self-continuation from fresh
    state); None ends the run."""
    import asyncio

    await client.query(prompt)
    while True:
        async def consume_turn():
            async for message in client.receive_response():
                handle_message(message)

        turn = asyncio.create_task(consume_turn())
        operator = asyncio.create_task(next_operator_message())
        done, _ = await asyncio.wait((turn, operator), return_when=asyncio.FIRST_COMPLETED)
        if operator in done:
            text = operator.result()
            if not turn.done():
                on_event({"type": "system", "subtype": "operator_interrupt", "payload": {}})
                await client.interrupt()
            await turn
            await client.query(text)
            continue

        # Close the tiny result-vs-message race before declaring the worker idle.
        done, _ = await asyncio.wait((operator,), timeout=0.5)
        if operator in done:
            await client.query(operator.result())
            continue
        operator.cancel()
        with suppress(asyncio.CancelledError):
            await operator
        # Idle: self-continue from fresh state, or end if nothing actionable remains.
        nxt = await next_driving_prompt() if next_driving_prompt else None
        if nxt:
            on_event({"type": "system", "subtype": "self_continue", "payload": {}})
            await client.query(nxt)
            continue
        return


async def run_hunt(program: dict, workspace_path: str, prompt: str, on_event,
                   next_operator_message=None, next_driving_prompt=None, **kwargs):
    """Run one autonomous hunt turn-set, forwarding each SDK message to `on_event`
    (a callable taking a {type, subtype?, payload} dict — wire it to the portal
    event API). Returns a summary. Requires the SDK + device/API auth."""
    backend = kwargs.get("backend", "claude")
    if backend == "codex":
        from .codex import run_hunt as run_codex
        return await run_codex(program, workspace_path, prompt, on_event,
                               next_operator_message=next_operator_message,
                               next_driving_prompt=next_driving_prompt, **kwargs)
    if backend == "opencode":
        from .opencode import run_hunt as run_opencode
        return await run_opencode(program, workspace_path, prompt, on_event,
                                  next_operator_message=next_operator_message,
                                  next_driving_prompt=next_driving_prompt, **kwargs)
    from claude_agent_sdk import (
        query, ClaudeSDKClient, AssistantMessage, ResultMessage, SystemMessage, TextBlock, ToolUseBlock,
        UserMessage, ToolResultBlock,
    )
    try:
        from claude_agent_sdk import RateLimitEvent
    except Exception:  # older SDKs
        RateLimitEvent = ()

    def _deny(tool_name, target, reason):
        on_event({"type": "scope_denied", "subtype": tool_name, "payload": {"target": target, "reason": reason}})

    options = to_sdk_options(program, workspace_path, on_deny=_deny, on_event=on_event, **kwargs)
    summary = {"session_id": None, "cost": 0.0, "turns": 0, "subtype": None, "tokens": 0}
    types = (
        AssistantMessage, ResultMessage, SystemMessage, TextBlock, ToolUseBlock,
        RateLimitEvent, UserMessage, ToolResultBlock,
    )

    if next_operator_message:
        async with ClaudeSDKClient(options=options) as client:
            await _run_steerable(
                client, prompt, next_operator_message,
                lambda message: _handle_sdk_message(message, types, on_event, summary), on_event,
                next_driving_prompt=next_driving_prompt,
            )
        return summary

    async for message in query(prompt=prompt, options=options):
        _handle_sdk_message(message, types, on_event, summary)
    return summary


# System-event policy (mirrors oh-my-ctf): thinking_tokens becomes a token-meter
# signal (type "thinking"), a small whitelist of subtypes become real entries, and
# everything else (hook_started/hook_response/status ticks, ...) is DROPPED so the
# console isn't flooded with empty "system" lines.
_KEEP_SYSTEM_SUBTYPES = {
    "init", "compact_boundary", "model_refusal_fallback", "worker_shutting_down",
    "operator_interrupt", "self_continue",
}


def _forward_system(message, on_event) -> None:
    subtype = getattr(message, "subtype", None)
    data = getattr(message, "data", None) or {}
    if subtype == "thinking_tokens":
        # a meter signal, not a transcript line
        on_event({"type": "thinking", "payload": {"tokens": data.get("estimated_tokens", 0)}})
        return
    if subtype in _KEEP_SYSTEM_SUBTYPES:
        on_event({"type": "system", "subtype": subtype, "payload": {
            key: data[key] for key in ("model", "session_id") if data.get(key)
        }})
    # else: drop (no empty-system spam)


def _sum_usage_tokens(usage: dict) -> int:
    def n(*keys):
        for k in keys:
            v = usage.get(k) if isinstance(usage, dict) else None
            if v is not None:
                return int(v)
        return 0
    return n("input_tokens", "inputTokens") + n("output_tokens", "outputTokens")


def make_portal_sink(program_id: int, post, budget_usd: float | None = None):
    """Return an `on_event` callable for run_hunt that persists each event to the
    portal (POST /programs/<pid>/events) and, on a `result` event, upserts the
    program's agent session (cost + back to idle). `post` is injected as
    (path, json_body)->response so this is testable without HTTP.

    The portal redacts secrets on write; this just forwards {type, subtype, payload}."""

    alerted = set()
    recorded_results = set()

    def on_event(event: dict):
        payload = event.get("payload") or {}
        record_key = payload.get("record_key") if event.get("type") == "result" else None
        if record_key and record_key in recorded_results:
            return
        if record_key:
            recorded_results.add(record_key)
        try:
            post(f"/programs/{program_id}/events", {
                "type": event.get("type", "event"),
                "subtype": event.get("subtype"),
                "payload": event.get("payload") or {},
            })
        except Exception:
            pass  # never let telemetry break the hunt loop
        if event.get("type") == "result":
            body = {}
            if payload.get("cost") is not None:
                body["cost_delta_usd"] = payload["cost"]
            if payload.get("tokens") is not None:
                body["token_delta"] = payload["tokens"]
            if payload.get("record_key"):
                body["record_key"] = payload["record_key"]
            try:
                if body:
                    post(f"/programs/{program_id}/agent-session", body)
            except Exception:
                pass
            if budget_usd and payload.get("cost") is not None:
                utilization = float(payload["cost"]) / budget_usd
                for threshold in (0.5, 0.8, 1.0):
                    if utilization >= threshold and threshold not in alerted:
                        alerted.add(threshold)
                        try:
                            post(f"/programs/{program_id}/events", {
                                "type": "cost_alert", "subtype": f"{int(threshold * 100)}_percent",
                                "payload": {"utilization": utilization, "budget_usd": budget_usd},
                            })
                        except Exception:
                            pass
        elif event.get("type") == "system" and event.get("subtype") == "init":
            model = (event.get("payload") or {}).get("model")
            if model:
                try:
                    post(f"/programs/{program_id}/agent-session", {"model": model})
                except Exception:
                    pass

    return on_event
