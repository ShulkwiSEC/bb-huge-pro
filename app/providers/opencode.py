"""OpenCode runtime using the official server's HTTP and SSE APIs."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
from contextlib import suppress
from pathlib import Path


def binary() -> str | None:
    return os.environ.get("BB_HUGE_OPENCODE_BIN") or shutil.which("opencode") or str(
        os.path.expanduser("~/.opencode/bin/opencode")
    )


def available() -> bool:
    path = binary()
    return bool(path and os.path.isfile(path) and os.access(path, os.X_OK))


def _agents_config() -> dict:
    root = Path(__file__).resolve().parents[2] / ".opencode"
    try:
        names = json.loads((root / "coordinators.json").read_text())["coordinators"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    return {
        name: {
            "description": f"Native {name} specialist",
            "mode": "subagent",
            "prompt": f"{{file:{root / 'agents' / (name + '.md')}}}",
            "permission": {"task": "deny"},
        }
        for name in names if (root / "agents" / f"{name}.md").is_file()
    }


class Instance:
    def __init__(self, workspace: str, config: dict):
        self.workspace, self.config = workspace, config
        self.process = None
        self.http = None
        self.base = None

    async def __aenter__(self):
        import httpx

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = os.environ.copy()
        env["OPENCODE_CONFIG_CONTENT"] = json.dumps(self.config)
        self.process = subprocess.Popen(
            [binary(), "serve", "--hostname=127.0.0.1", f"--port={port}"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env=env,
        )
        self.base = f"http://127.0.0.1:{port}"
        self.http = httpx.AsyncClient(timeout=None)
        try:
            deadline = asyncio.get_running_loop().time() + 60
            while asyncio.get_running_loop().time() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError(f"OpenCode server exited with code {self.process.returncode}")
                try:
                    response = await self.http.get(f"{self.base}/global/health", timeout=.5)
                    response.raise_for_status()
                    return self
                except Exception:
                    await asyncio.sleep(.05)
            raise TimeoutError("OpenCode server did not become healthy within 60 seconds")
        except BaseException:
            await self.__aexit__()
            raise

    async def __aexit__(self, *_args):
        if self.http:
            await self.http.aclose()
        if self.process and self.process.poll() is None:
            with suppress(ProcessLookupError):
                self.process.terminate()
            try:
                await asyncio.wait_for(asyncio.to_thread(self.process.wait), 5)
            except TimeoutError:
                with suppress(ProcessLookupError):
                    self.process.kill()
                await asyncio.to_thread(self.process.wait)

    def params(self):
        return {"directory": self.workspace}

    async def abort(self, session_id):
        response = await self.http.post(f"{self.base}/session/{session_id}/abort", params=self.params())
        response.raise_for_status()


def _event(raw, on_event, seen):
    kind, props = raw.get("type"), raw.get("properties") or {}
    part = props.get("part") or {}
    part_id = part.get("id")
    state = part.get("state") or {}
    if kind == "message.part.updated" and part.get("type") == "text" and part.get("time", {}).get("end"):
        if part_id not in seen:
            seen.add(part_id)
            on_event({"type": "assistant", "payload": {"text": part.get("text", "")}})
    elif kind == "message.part.updated" and part.get("type") == "tool":
        status = state.get("status")
        key = (part_id, status)
        if key in seen:
            return
        seen.add(key)
        if status == "running":
            on_event({"type": "tool_call", "subtype": part.get("tool"), "payload": {
                "tool_use_id": part.get("callID"), "input": state.get("input") or {},
            }})
        elif status in {"completed", "error"}:
            on_event({"type": "tool_result", "subtype": status, "payload": {
                "tool_use_id": part.get("callID"), "text": state.get("output") or state.get("error") or "",
            }})
    elif kind == "session.error":
        error = props.get("error") or {}
        data = error.get("data") or {}
        on_event({"type": "error", "subtype": error.get("name"), "payload": {"text": data.get("message")}})


async def _turn(instance, session_id, prompt, on_event):
    response = await instance.http.send(instance.http.build_request(
        "GET", f"{instance.base}/event", params=instance.params()), stream=True)
    response.raise_for_status()
    send = asyncio.create_task(instance.http.post(
        f"{instance.base}/session/{session_id}/message", params=instance.params(),
        json={"parts": [{"type": "text", "text": prompt}]}, timeout=None,
    ))
    seen = set()
    lines = response.aiter_lines().__aiter__()
    try:
        while True:
            line = asyncio.create_task(lines.__anext__())
            done, _ = await asyncio.wait((line, send), return_when=asyncio.FIRST_COMPLETED)
            if send in done:
                if not line.done():
                    line.cancel()
                result = await send
                result.raise_for_status()
                return result.json()
            try:
                value = line.result()
            except StopAsyncIteration:
                await response.aclose()
                response = await instance.http.send(instance.http.build_request(
                    "GET", f"{instance.base}/event", params=instance.params()), stream=True)
                response.raise_for_status()
                lines = response.aiter_lines().__aiter__()
                continue
            if value.startswith("data: "):
                _event(json.loads(value[6:]), on_event, seen)
    finally:
        await response.aclose()
        if not send.done():
            send.cancel()
            with suppress(asyncio.CancelledError):
                await send


async def run_hunt(program, workspace_path, prompt, on_event, *, next_operator_message=None,
                   next_driving_prompt=None, resume_session_id=None, mcp_command=None, model=None, **_kwargs):
    from .instructions import hunt_instructions

    command = mcp_command or ["python", "mcp_server.py"]
    prompt = hunt_instructions(
        field=program.get("field"), tech_stack=program.get("tech_stack"),
        backend="opencode", platform=program.get("platform"), program=program,
    ) + "\n\n# Current operator task\n\n" + prompt
    config = {"permission": {"*": "allow", "question": "deny"}, "lsp": False,
              "formatter": False, "agent": _agents_config(),
              "instructions": [
                  str(Path(__file__).resolve().parents[2] / ".opencode/context.md"),
                  str(Path(workspace_path) / "CLAUDE.md"),
              ],
              "mcp": {"bb-huge": {"type": "local", "command": command, "enabled": True}}}
    if model:
        config["model"] = model
    summary = {"session_id": None, "cost": 0.0, "turns": 0, "tokens": 0, "subtype": None}
    async with Instance(workspace_path, config) as instance:
        session = None
        if resume_session_id:
            probe = await instance.http.get(f"{instance.base}/session/{resume_session_id}", params=instance.params())
            if probe.is_success:
                session = probe.json()
        if session is None:
            response = await instance.http.post(f"{instance.base}/session", params=instance.params(), json={})
            response.raise_for_status()
            session = response.json()
        session_id = session["id"]
        summary["session_id"] = session_id
        on_event({"type": "system", "subtype": "init", "payload": {
            "provider": "opencode", "session_id": session_id, "model": model,
        }})
        current = prompt
        while current:
            started = asyncio.get_running_loop().time()
            task = asyncio.create_task(_turn(instance, session_id, current, on_event))
            operator = asyncio.create_task(next_operator_message()) if next_operator_message else None
            done, _ = await asyncio.wait({task, operator} if operator else {task}, return_when=asyncio.FIRST_COMPLETED)
            if operator and operator in done:
                current = operator.result()
                if not task.done():
                    on_event({"type": "system", "subtype": "operator_interrupt", "payload": {}})
                    await instance.abort(session_id)
                with suppress(Exception):
                    await task
                continue
            result = await task
            if operator:
                operator.cancel()
                with suppress(asyncio.CancelledError):
                    await operator
            info = result.get("info") or {}
            tokens = info.get("tokens") or {}
            total = int(tokens.get("total") or 0)
            summary["turns"] += 1
            summary["tokens"] += total
            cost = info.get("cost")
            if cost is not None:
                summary["cost"] += float(cost)
            on_event({"type": "context_usage", "payload": {
                "input_tokens": int(tokens.get("input") or 0),
                "cached_tokens": int((tokens.get("cache") or {}).get("read") or 0),
                "output_tokens": int(tokens.get("output") or 0),
                "reasoning_tokens": int(tokens.get("reasoning") or 0),
                "total_tokens": total,
                "model": "/".join(filter(None, (info.get("providerID"), info.get("modelID")))) or model,
            }})
            on_event({"type": "result", "subtype": "completed", "payload": {
                "cost": cost, "tokens": total,
                "duration_ms": int((asyncio.get_running_loop().time() - started) * 1000),
                "record_key": f"opencode:{info.get('id') or session_id}:{summary['turns']}",
            }})
            nxt = await next_driving_prompt() if next_driving_prompt else None
            if nxt:
                on_event({"type": "system", "subtype": "self_continue", "payload": {}})
                current = nxt
                continue
            break
    return summary
