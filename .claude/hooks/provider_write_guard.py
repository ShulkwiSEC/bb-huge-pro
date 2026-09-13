#!/usr/bin/env python3
"""Reject provider writes that bypass the canonical harness source."""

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
    for marker in (".claude/", ".codex/", ".opencode/", "programs/"):
        embedded = f"/{marker}"
        if embedded in normalized:
            normalized = marker + normalized.split(embedded, 1)[1]
            break
    name = PurePosixPath(normalized).name
    if name == ".env" or name.startswith(".env.") or name == "secrets.md":
        return "secrets and environment files are never agent-editable"
    generated = ((".codex/agents", ".codex/rules", ".opencode/agents", ".opencode/rules")
                 if provider == "claude" else (".codex/agents", ".codex/rules"))
    if normalized.startswith(generated):
        return "generated provider files are read-only; edit .claude/ and run both sync generators"
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=("claude", "codex", "opencode"), required=True)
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
