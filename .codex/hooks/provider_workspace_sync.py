#!/usr/bin/env python3
"""Best-effort post-tool DB→workspace sync for provider-native hooks."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path


MUTATING = re.compile(r"(?:create|log|update|patch|delete|promote|save|add|import|generate|answer|claim|release)", re.I)


def is_worker(root):
    return (root / ".bb-worktree.json").is_file()


def values(value):
    yield value
    if isinstance(value, dict):
        for child in value.values():
            yield from values(child)
    elif isinstance(value, list):
        for child in value:
            yield from values(child)
    elif isinstance(value, str):
        try:
            yield from values(json.loads(value))
        except (TypeError, ValueError, json.JSONDecodeError):
            return


def program_id(payload, root):
    for value in values(payload):
        if isinstance(value, dict) and value.get("program_id") is not None:
            try:
                return int(value["program_id"])
            except (TypeError, ValueError):
                pass
    prompt = root / "CLAUDE.md"
    if prompt.exists():
        match = re.search(r"^Program ID:\s*(\d+)\s*$", prompt.read_text(errors="replace"), re.MULTILINE)
        if match:
            return int(match.group(1))
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=("claude", "codex", "opencode"), required=True)
    parser.add_argument("--tool", default="")
    args = parser.parse_args()
    if args.provider == "opencode":
        payload = {}
    else:
        try:
            payload = json.load(sys.stdin)
        except (json.JSONDecodeError, TypeError):
            payload = {}
    tool = str(args.tool or payload.get("tool_name") or payload.get("tool") or payload.get("name") or "")
    if "bb_" not in tool or not MUTATING.search(tool):
        return 0
    root = Path(payload.get("cwd") or os.getcwd()).resolve()
    while root != root.parent and not (root / ".bb-continuity").is_dir():
        root = root.parent
    if is_worker(root):
        return 0
    pid = program_id(payload, root)
    if pid is None:
        return 0
    # Use THIS harness's own bb.py (the hook lives at <namespace>/hooks/…, so
    # parents[1] is .claude/.codex/.opencode as appropriate — never borrow another
    # provider's copy). See harness-integrity.md. If the own copy is missing, skip
    # (best-effort) rather than reach into another provider's harness.
    cli = Path(__file__).resolve().parents[1] / "skills" / "bb-huge" / "scripts" / "bb.py"
    if not cli.exists():
        return 0
    try:
        subprocess.run(
            [sys.executable, str(cli), "workspace", "sync", "--program", str(pid), "--json"],
            cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=15, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
