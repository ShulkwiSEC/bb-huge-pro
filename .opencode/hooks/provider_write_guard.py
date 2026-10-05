#!/usr/bin/env python3
"""Reject structured writes to generated harnesses and secret files."""

import argparse
import json
import sys
import re
from pathlib import PurePosixPath


def _paths(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key.lower() in {"file_path", "filepath", "path", "filename"} and isinstance(item, str):
                yield item
            if key.lower() in {"command", "patch"} and isinstance(item, str):
                yield from re.findall(r"(?m)^\*\*\* (?:Add|Update|Delete) File:\s*(.+)$", item)
            yield from _paths(item)
    elif isinstance(value, list):
        for item in value:
            yield from _paths(item)


def protected_path(path: str, provider: str) -> str | None:
    normalized = str(PurePosixPath(path.replace("\\", "/").removeprefix("./")))
    while normalized.startswith("../"):
        normalized = normalized[3:]
    for marker in (".claude/", ".codex/", ".opencode/", ".github/", "programs/"):
        embedded = f"/{marker}"
        if embedded in normalized:
            normalized = marker + normalized.split(embedded, 1)[1]
            break
    name = PurePosixPath(normalized).name
    if name == ".env" or name.startswith(".env.") or name == "secrets.md":
        return "secrets and environment files are never agent-editable"
    if normalized.startswith(".codex/prompts/"):
        return None
    if normalized.startswith((".codex/", ".opencode/")):
        return "generated provider harnesses are read-only; edit .claude/ and run scripts/sync_harness.py"
    if normalized.startswith((".github/agents/", ".github/hooks/")) or normalized in {
        ".github/mcp.json", ".github/copilot-instructions.md"
    }:
        return "generated Copilot harness files are read-only; edit .claude/ and run scripts/sync_harness.py"
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=("claude", "codex", "opencode", "copilot"), required=True)
    args = parser.parse_args()
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, TypeError):
        return 0
    for path in _paths(payload):
        reason = protected_path(path, args.provider)
        if reason:
            print(f"[WRITE_BLOCKED] {reason}: {path}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
