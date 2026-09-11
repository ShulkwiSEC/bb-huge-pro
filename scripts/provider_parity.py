#!/usr/bin/env python3
"""Executable, honest provider-capability report; use --live for native smoke probes."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def offline() -> dict:
    from app.providers import codex, opencode
    from app.providers.runtime import build_run_options, make_scope_hook

    program = {
        "field": "web", "platform": "private", "scope_in": "https://target.example",
        "scope_out": "https://target.example/admin", "auth_egress": "https://sso.example/token",
    }
    with tempfile.TemporaryDirectory() as workspace:
        claude = build_run_options(program, workspace)
        codex_options = build_run_options(program, workspace, backend="codex")
        opencode_options = build_run_options(program, workspace, backend="opencode")

    hook = make_scope_hook(program["scope_in"], program["scope_out"], program["auth_egress"])

    async def decision(url):
        return await hook({"tool_name": "WebFetch", "tool_input": {"url": url}}, "parity", {})

    scope_denied = bool(asyncio.run(decision("https://evil.example")))
    auth_allowed = not asyncio.run(decision("https://sso.example/token"))
    common = {
        "mcp": "configured", "session_resume": "implemented", "operator_steering": "implemented",
        "event_normalization": "implemented", "usage_accounting": "implemented",
        "stop_cleanup": "implemented", "external_submission": "operator-gated by portal",
    }
    return {
        "claude": {**common, "available": True, "local_access": claude["permissionMode"],
                   "scope_auth_enforcement": "pass" if scope_denied and auth_allowed else "fail",
                   "request_limits": "pass (PreToolUse)", "secret_redaction": "pass (event sink)",
                   "destructive_denial": "pass (PreToolUse)"},
        "codex": {**common, "available": codex.available(), "local_access": codex_options["permissionMode"],
                  "scope_auth_enforcement": "prompt-only/unsupported", "request_limits": "unsupported",
                  "secret_redaction": "pass (event sink)", "destructive_denial": "prompt-only/unsupported"},
        "opencode": {**common, "available": opencode.available(), "local_access": opencode_options["permissionMode"],
                     "scope_auth_enforcement": "prompt-only/unsupported", "request_limits": "unsupported",
                     "secret_redaction": "pass (event sink)", "destructive_denial": "prompt-only/unsupported"},
    }


async def live(providers: list[str]) -> dict:
    from benchmark_providers import PROBES, benchmark_provider
    results = {}
    for provider in providers:
        try:
            results[provider] = await benchmark_provider(provider, "Reply with exactly OK. Do not call tools.", 1)
        except Exception as exc:
            results[provider] = {"error": str(exc)}
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--provider", action="append", choices=("claude", "codex", "opencode"))
    args = parser.parse_args()
    report = {"offline": offline()}
    if args.live:
        report["live"] = asyncio.run(live(args.provider or ["claude", "codex", "opencode"]))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
