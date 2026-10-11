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


# Must track SYNCED_DIRS/SYNCED_FILES/GENERATED_DIRS/GENERATED_FILES in
# scripts/sync_codex_harness.py and scripts/sync_opencode_harness.py. Only
# paths actually written by those scripts are generated; everything else
# under .codex/ and .opencode/ (opencode.json, coordinators-local.json,
# oh-my-opencode-slim.json, package.json, agent/, commands/, ...) is
# hand-authored project config and must stay editable.
_GENERATED = {
    ".codex/": {
        "dirs": ("rules/", "skills/", "hooks/", "references/", "agents/"),
        "files": ("coordinators.json", "mcp-catalog.json", "config.toml", "prompts/bb-huge.md"),
    },
    ".opencode/": {
        "dirs": (
            "rules/", "skills/", "hooks/", "references/", "agents/", "agent/",
            "oh-my-opencode-slim/", "plugins/", "modes/",
        ),
        "files": ("coordinators.json", "context.md"),
    },
}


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
    for base, spec in _GENERATED.items():
        if not normalized.startswith(base):
            continue
        rel = normalized[len(base):]
        if rel in spec["files"] or any(rel.startswith(d) for d in spec["dirs"]):
            return "generated provider harnesses are read-only; edit .claude/ and run scripts/sync_harness.py"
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
