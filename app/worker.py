"""Autonomous hunt worker — launches one program's hunt against the live portal.

Runs as a standalone process (under .venv, where claude_agent_sdk lives):

    .venv/bin/python -m app.worker <program_id> [--budget 3] [--max-turns 20] [--prompt "..."]

It talks to the running portal over HTTP (BB_HUGE_URL + DEV_KEY from env), so it is
decoupled from the Flask app context. It: loads the program, preflights (scope +
auth + budget), marks the agent session running, streams the SDK hunt into the
portal's ordered event log via make_portal_sink, and marks it idle/stopped at the end.

The system prompt (persona + scope + field routing) is assembled by
app.providers.instructions; the scope-guard PreToolUse hook denies out-of-scope
hosts in-loop. See documentations/system/07-sdk-harness.md.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections import deque

import requests

from .providers import runtime as rt

DEFAULT_PROMPT = (
    "Begin or continue this program's hunt. First read the program brief "
    "(bb_get_program_brief), .bb-hunt-progress, and long-term-goal.md / short-term-goals.md; "
    "reconcile the checkpoint with any newer evidence. Then advance the first incomplete, "
    "currently-safe short-term goal: recon in scope, log and PRIORITISE observations "
    "(hot/warm/cold + rationale), promote and test the most promising, and capture evidence "
    "in the portal. Stay strictly in scope; never submit externally. Checkpoint progress and "
    "run the memory checkpoint before finishing."
)


def _base_url() -> str:
    return os.environ.get("BB_HUGE_URL", "http://127.0.0.1:5500").rstrip("/")


def build_portal_poster(base_url: str | None = None, dev_key: str | None = None):
    """Return post(path, json_body) -> parsed JSON, hitting the portal REST API."""
    base = (base_url or _base_url()).rstrip("/")
    key = dev_key or os.environ.get("DEV_KEY", "")
    session = requests.Session()
    session.headers.update({"X-Dev-Key": key, "Content-Type": "application/json"})

    def post(path: str, body: dict):
        resp = session.post(f"{base}/api/v1{path}", json=body, timeout=30)
        resp.raise_for_status()
        return resp.json() if resp.content else {}

    return post


def _get_program(base_url: str, dev_key: str, program_id: int) -> dict:
    resp = requests.get(
        f"{base_url}/api/v1/programs/{program_id}",
        headers={"X-Dev-Key": dev_key},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def _get_agent_session(base_url: str, dev_key: str, program_id: int) -> dict | None:
    resp = requests.get(
        f"{base_url}/api/v1/programs/{program_id}/agent-session",
        headers={"X-Dev-Key": dev_key},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def _get_total_cost(base_url: str, dev_key: str) -> float:
    resp = requests.get(f"{base_url}/api/v1/stats", headers={"X-Dev-Key": dev_key}, timeout=30)
    resp.raise_for_status()
    return float(resp.json().get("agent_cost_usd", 0.0))


def _operator_message_reader(base_url: str, dev_key: str, program_id: int, after: int):
    """Yield new operator messages from the existing ordered event log."""
    cursor = after
    pending = deque()

    async def next_message():
        nonlocal cursor
        while True:
            if pending:
                return pending.popleft()

            def fetch():
                response = requests.get(
                    f"{base_url}/api/v1/programs/{program_id}/events",
                    params={"after": cursor, "limit": 200},
                    headers={"X-Dev-Key": dev_key}, timeout=30,
                )
                response.raise_for_status()
                return response.json()

            data = await asyncio.to_thread(fetch)
            for event in data.get("events", []):
                cursor = max(cursor, int(event.get("seq") or 0))
                if event.get("type") == "you" and (event.get("payload") or {}).get("text"):
                    pending.append(event["payload"]["text"])
            if not pending:
                await asyncio.sleep(0.5)

    return next_message


def _workspace_path(program: dict) -> str:
    root = os.environ.get("PROGRAMS_ROOT") or os.path.join(os.getcwd(), "programs")
    return os.path.join(root, program["workspace_slug"])


async def hunt(program_id: int, *, prompt: str | None = None, budget_usd: float | None = None,
               backend: str | None = None, max_turns: int | None = None, model: str | None = None) -> dict:
    base = _base_url()
    dev_key = os.environ.get("DEV_KEY", "")
    program = _get_program(base, dev_key, program_id)
    previous_session = _get_agent_session(base, dev_key, program_id)
    workspace = _workspace_path(program)
    from .providers.config import resolve
    effective = resolve(workspace, {"backend": backend, "model": model, "budget_usd": budget_usd})
    backend = effective["values"]["backend"]
    model = effective["values"]["model"]
    budget_usd = effective["values"]["budget_usd"]

    post = build_portal_poster(base, dev_key)

    ok, reason = rt.preflight(
        program, backend=backend,
        running_total_usd=_get_total_cost(base, dev_key), live=True,
    )
    if not ok:
        # Surface the refusal in the console instead of dying silently (the #1
        # "says started but nothing happens" cause is running the worker where the
        # SDK / device auth aren't present — e.g. inside the Docker container).
        print(f"[worker] preflight refused: {reason}", file=sys.stderr)
        try:
            post(f"/programs/{program_id}/events",
                 {"type": "error", "subtype": "preflight_refused", "payload": {"reason": reason}})
            post(f"/programs/{program_id}/agent-session", {"status": "error"})
        except Exception as exc:
            print(f"[worker] could not report refusal: {exc}", file=sys.stderr)
        return {"started": False, "reason": reason}

    # mark running + capture backend
    try:
        post(f"/programs/{program_id}/agent-session", {"backend": backend, "status": "running"})
    except Exception as exc:
        print(f"[worker] could not mark session running: {exc}", file=sys.stderr)

    budget_usd = budget_usd if budget_usd is not None else rt.default_budget_usd()
    sink = rt.make_portal_sink(program_id, post, budget_usd=budget_usd)
    kwargs = {"backend": backend}
    if previous_session and previous_session.get("backend") == backend:
        kwargs["resume_session_id"] = previous_session.get("provider_session_id")
    kwargs["budget_usd"] = budget_usd
    kwargs["next_operator_message"] = _operator_message_reader(
        base, dev_key, program_id, (previous_session or {}).get("last_seq") or 0,
    )
    if model:
        kwargs["model"] = model
    # Launch the bb-huge MCP server under THIS interpreter (the .venv python, which
    # has mcp + requests) with an absolute path — the default "python mcp_server.py"
    # would resolve against the workspace cwd and the wrong interpreter.
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    kwargs["mcp_command"] = [sys.executable, os.path.join(repo_root, "mcp_server.py")]

    print(f"[worker] starting live hunt: program={program_id} ({program['name']}) "
          f"backend={backend} budget={budget_usd if budget_usd is not None else 'operator-unlimited'} "
          f"scope={program.get('scope_in','')[:60]!r}")
    summary = {"session_id": None, "cost": 0.0, "turns": 0, "tokens": 0, "subtype": None}
    timeout_seconds = int(os.environ.get("BB_HUGE_HUNT_TIMEOUT_SECONDS", "3600"))
    if max_turns is not None:
        kwargs["max_turns"] = max_turns
    try:
        summary = await asyncio.wait_for(
            rt.run_hunt(program, workspace, prompt or DEFAULT_PROMPT, sink, **kwargs),
            timeout=timeout_seconds,
        )
        if summary.get("session_id"):
            post(f"/programs/{program_id}/agent-session", {
                "provider_session_id": summary["session_id"],
                "status": "idle",
            })
    except asyncio.TimeoutError:
        summary["subtype"] = "time_limit"
        sink({"type": "error", "subtype": "time_limit", "payload": {
            "text": f"Hunt stopped after the {timeout_seconds}s time limit",
        }})
    finally:
        try:
            sink({"type": "session_end", "subtype": summary.get("subtype"), "payload": {
                "text": "Hunt worker finished; send a message to resume.",
            }})
        except Exception:
            pass
        try:
            post(f"/programs/{program_id}/agent-session", {"status": "idle"})
        except Exception:
            pass
    print(f"[worker] done: {summary}")
    return {"started": True, **summary}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run one program's autonomous hunt.")
    parser.add_argument("program_id", type=int)
    parser.add_argument("--budget", type=float, default=None, help="per-hunt USD cap")
    parser.add_argument("--max-turns", type=int, default=None)
    parser.add_argument("--backend", default=None, choices=["claude", "codex", "opencode"])
    parser.add_argument("--model", default=None, help="optional model override, e.g. claude-sonnet-5 (cheaper breadth)")
    parser.add_argument("--prompt", default=None)
    parser.add_argument("--dry-run", action="store_true", help="preflight only, do not run")
    args = parser.parse_args(argv)

    if args.dry_run:
        base, key = _base_url(), os.environ.get("DEV_KEY", "")
        program = _get_program(base, key, args.program_id)
        ok, reason = rt.preflight(program, backend=args.backend, live=True)
        print(f"[worker] dry-run preflight for {program['name']}: {'OK' if ok else 'REFUSED'} — {reason}")
        return 0 if ok else 1

    result = asyncio.run(
        hunt(args.program_id, prompt=args.prompt, budget_usd=args.budget,
             backend=args.backend, max_turns=args.max_turns, model=args.model)
    )
    return 0 if result.get("started") else 1


if __name__ == "__main__":
    raise SystemExit(main())
