"""Native Codex SDK runtime for autonomous hunts."""

from __future__ import annotations

import asyncio
import random
from pathlib import Path


def available() -> bool:
    try:
        import openai_codex  # noqa: F401
        return True
    except Exception:
        return False


async def _retry(operation, emit):
    from openai_codex import is_retryable_error

    delay = .25
    for attempt in range(3):
        try:
            return await operation()
        except Exception as exc:
            if attempt == 2 or not is_retryable_error(exc):
                raise
            emit({"type": "retry", "subtype": "provider_overload", "payload": {"attempt": attempt + 1}})
            await asyncio.sleep(delay + random.uniform(0, delay * .2))
            delay *= 2


def _mcp_config(command: list[str]) -> dict:
    return {"bb_huge": {"command": command[0], "args": command[1:]}}


def _agents_config() -> dict:
    root = Path(__file__).resolve().parents[2] / ".codex" / "native-agents"
    agents = {path.stem: {"config_file": str(path)} for path in root.glob("*.toml")}
    return {"max_threads": len(agents) + 2, **agents} if agents else {}


def _item_event(item, emit):
    name = type(item).__name__
    if name == "AgentMessageThreadItem":
        emit({"type": "assistant", "payload": {"text": item.text}})
    elif name == "CommandExecutionThreadItem":
        emit({"type": "tool_result", "subtype": "exec", "payload": {
            "command": item.command, "exit_code": item.exit_code,
        }})
    elif name == "McpToolCallThreadItem":
        emit({"type": "tool_call", "subtype": f"{item.server}.{item.tool}", "payload": {
            "input": item.arguments,
        }})


async def _consume(turn, emit, summary):
    started = asyncio.get_running_loop().time()
    usage = None
    async for event in turn.stream():
        payload = event.payload
        name = type(payload).__name__
        if name == "ItemCompletedNotification":
            _item_event(payload.item.root if hasattr(payload.item, "root") else payload.item, emit)
        elif name == "ThreadTokenUsageUpdatedNotification":
            usage = payload.token_usage
            total = usage.total
            emit({"type": "context_usage", "payload": {
                "input_tokens": total.input_tokens,
                "cached_tokens": total.cached_input_tokens,
                "output_tokens": total.output_tokens,
                "reasoning_tokens": total.reasoning_output_tokens,
                "total_tokens": total.total_tokens,
                "context_window": usage.model_context_window,
            }})
        elif name == "TurnCompletedNotification":
            status = payload.turn
            summary["subtype"] = status.status.value
            if status.error is not None:
                raise RuntimeError(status.error.message)
    # `total` is cumulative for the thread; accounting must use this turn only.
    total_tokens = usage.last.total_tokens if usage else 0
    summary["tokens"] += total_tokens
    emit({"type": "result", "subtype": summary.get("subtype"), "payload": {
        "cost": None, "tokens": total_tokens,
        "duration_ms": int((asyncio.get_running_loop().time() - started) * 1000),
        "record_key": f"codex:{turn.id}",
    }})


async def run_hunt(program, workspace_path, prompt, on_event, *, next_operator_message=None,
                   next_driving_prompt=None, resume_session_id=None, mcp_command=None, model=None, **_kwargs):
    from openai_codex import ApprovalMode, AsyncCodex, CodexConfig, Sandbox
    from .instructions import hunt_instructions

    command = mcp_command or ["python", "mcp_server.py"]
    instructions = hunt_instructions(
        field=program.get("field"), tech_stack=program.get("tech_stack"),
        backend="codex", platform=program.get("platform"), program=program,
    )
    summary = {"session_id": None, "cost": 0.0, "turns": 0, "tokens": 0, "subtype": None}
    config = CodexConfig(cwd=workspace_path, env={"BB_HUGE_PROJECT_ROOT": str(Path(__file__).resolve().parents[2])})
    async with AsyncCodex(config) as client:
        async def open_thread():
            common = {"cwd": workspace_path, "sandbox": Sandbox.full_access,
                      "approval_mode": ApprovalMode.deny_all, "model": model}
            if resume_session_id:
                try:
                    return await client.thread_resume(resume_session_id, **common)
                except Exception:
                    on_event({"type": "system", "subtype": "session_recreated", "payload": {"provider": "codex"}})
            return await client.thread_start(
                **common, developer_instructions=instructions,
                config={"mcp_servers": _mcp_config(command), "agents": _agents_config()},
            )

        thread = await _retry(open_thread, on_event)
        summary["session_id"] = thread.id
        on_event({"type": "system", "subtype": "init", "payload": {
            "provider": "codex", "session_id": thread.id, "model": model,
        }})
        current = prompt
        while current:
            turn = await _retry(lambda: thread.turn(current), on_event)
            summary["turns"] += 1
            consumer = asyncio.create_task(_consume(turn, on_event, summary))
            if not next_operator_message:
                await consumer
                nxt = await next_driving_prompt() if next_driving_prompt else None
                if nxt:
                    on_event({"type": "system", "subtype": "self_continue", "payload": {}})
                    current = nxt
                    continue
                break
            operator = asyncio.create_task(next_operator_message())
            done, _ = await asyncio.wait((consumer, operator), return_when=asyncio.FIRST_COMPLETED)
            if operator in done:
                current = operator.result()
                if not consumer.done():
                    on_event({"type": "system", "subtype": "operator_interrupt", "payload": {}})
                    await turn.interrupt()
                await consumer
                continue
            operator.cancel()
            try:
                await operator
            except asyncio.CancelledError:
                pass
            nxt = await next_driving_prompt() if next_driving_prompt else None
            if nxt:
                on_event({"type": "system", "subtype": "self_continue", "payload": {}})
                current = nxt
                continue
            break
    return summary
