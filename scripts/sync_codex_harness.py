#!/usr/bin/env python3
"""Regenerate the Codex rules, agents, skills, and native-agent manifests.

Why a copy instead of a symlink: a symlink makes .codex/rules/orchestration.md
and .claude/rules/orchestration.md the same bytes — including any literal
".claude/rules/..." text inside the prose. That's harmless when both paths
happen to resolve to the same file, but it means a Codex-facing rule or agent
definition can never say ".codex/..." about itself; it reads as depending on
Claude's directory to function even when nothing is actually broken.

.claude/ stays the single hand-authored source. This script copies rules/,
agents/, skills/ (dereferencing any inner symlinks — e.g. a marketplace skill
mirrored from .agents/skills/ — so .codex/'s copy is always plain files) and
rewrites operational ".claude/..." path references inside text files to
".codex/...".

Within files that ARE rewritten, ".claude/agent-memory/..." and
".claude/settings.json" are left alone even there — those name Claude-specific
artifacts (per-agent memory dirs and settings.json) that
have no direct Codex equivalent, so ".codex/agent-memory/..." would be a
path that doesn't exist rather than a corrected one.

Usage: python3 scripts/sync_codex_harness.py
       python3 scripts/sync_codex_harness.py --check   # exit 1 if .codex/ is stale
"""

import json
import re
import shutil
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CLAUDE_DIR = REPO_ROOT / ".claude"
CODEX_DIR = REPO_ROOT / ".codex"

SYNCED_DIRS = ["rules", "agents", "skills"]
SYNCED_FILES = ["coordinators.json", "mcp-catalog.json"]
GENERATED_DIRS = ["native-agents"]

# Rewrite every ".claude/X" to ".codex/X" except these two prefixes, which
# name Claude-only runtime artifacts with no Codex equivalent.
_PROTECTED = ("agent-memory", "settings.json")
_REWRITE_RE = re.compile(
    r"\.claude/(?!" + "|".join(re.escape(p) for p in _PROTECTED) + r")"
)

_TEXT_SUFFIXES = {".md", ".json", ".txt", ".yaml", ".yml"}


def _rewrite(text: str) -> str:
    return _REWRITE_RE.sub(".codex/", text)


def _generate() -> dict[Path, bytes]:
    """Compute the full desired .codex/ tree as {relative_path: content}."""
    desired: dict[Path, bytes] = {}

    for name in SYNCED_DIRS:
        source_root = CLAUDE_DIR / name
        if not source_root.is_dir():
            continue
        for source in source_root.rglob("*"):
            if source.is_dir() or "__pycache__" in source.parts or source.suffix == ".pyc":
                continue
            rel = source.relative_to(CLAUDE_DIR)
            if source.suffix in _TEXT_SUFFIXES:
                text = source.read_text(errors="replace")
                text = _rewrite(text)
                desired[rel] = text.encode()
            else:
                desired[rel] = source.read_bytes()

    for name in SYNCED_FILES:
        source = CLAUDE_DIR / name
        if source.is_file():
            desired[Path(name)] = source.read_bytes()

    registry = CLAUDE_DIR / "coordinators.json"
    if registry.is_file():
        for canonical in json.loads(registry.read_text()).get("coordinators", []):
            source = CLAUDE_DIR / "agents" / f"{canonical}.md"
            if not source.is_file():
                continue
            text = source.read_text()
            description = ""
            if text.startswith("---"):
                frontmatter = text.split("---", 2)[1]
                for line in frontmatter.splitlines():
                    if line.startswith("description:"):
                        description = line.split(":", 1)[1].strip()
            native = canonical.replace("-", "_")
            config = (
                f"name = {json.dumps(native)}\n"
                f"description = {json.dumps(description)}\n"
                "developer_instructions = \"\"\"\n"
                f"Read `.codex/agents/{canonical}.md` in full and follow it as your role contract. "
                "Return evidence and the next discriminating action, not a transcript.\n\"\"\"\n"
            )
            desired[Path("native-agents") / f"{native}.toml"] = config.encode()

    return desired


def _current() -> dict[Path, bytes]:
    """What's actually on disk under .codex/ today, for the same relative
    paths this script owns — real files only, a stale symlink reads as
    absent so a full regenerate always replaces it."""
    current: dict[Path, bytes] = {}
    for name in SYNCED_DIRS:
        root = CODEX_DIR / name
        if not root.is_dir() or root.is_symlink():
            continue
        for path in root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                current[path.relative_to(CODEX_DIR)] = path.read_bytes()
    for name in SYNCED_FILES:
        path = CODEX_DIR / name
        if path.is_file() and not path.is_symlink():
            current[Path(name)] = path.read_bytes()
    for name in GENERATED_DIRS:
        root = CODEX_DIR / name
        if root.is_dir() and not root.is_symlink():
            for path in root.rglob("*"):
                if path.is_file() and not path.is_symlink():
                    current[path.relative_to(CODEX_DIR)] = path.read_bytes()
    return current


def _diff(desired: dict[Path, bytes], current: dict[Path, bytes]):
    added = sorted(set(desired) - set(current))
    removed = sorted(set(current) - set(desired))
    changed = sorted(p for p in set(desired) & set(current) if desired[p] != current[p])
    return added, removed, changed


def _validation_problems(desired: dict[Path, bytes]) -> list[str]:
    problems = []
    try:
        registry = json.loads(desired[Path("coordinators.json")])["coordinators"]
        if len(registry) != len(set(registry)):
            problems.append("duplicate coordinator names")
    except (KeyError, TypeError, json.JSONDecodeError):
        return ["invalid coordinators.json"]
    for rel, content in desired.items():
        if rel.parts[:1] == ("agents",) and rel.suffix == ".md":
            text = content.decode(errors="replace")
            name = re.search(r"^name:\s*(\S+)", text, re.MULTILINE)
            description = re.search(r"^description:\s*(\S.+)", text, re.MULTILINE)
            if not name or name.group(1) != rel.stem or not description:
                problems.append(f"invalid agent frontmatter: {rel}")
        if rel.parts[:1] == ("native-agents",) and rel.suffix == ".toml":
            try:
                tomllib.loads(content.decode())
            except tomllib.TOMLDecodeError:
                problems.append(f"invalid native agent TOML: {rel}")
    return problems


def main() -> None:
    desired = _generate()

    if "--check" in sys.argv:
        problems = _validation_problems(desired)
        if desired != _generate():
            problems.append("generation is nondeterministic")
        for name in SYNCED_DIRS + SYNCED_FILES + GENERATED_DIRS:
            target = CODEX_DIR / name
            if target.is_symlink():
                problems.append(f".codex/{name} is still a symlink")
        added, removed, changed = _diff(desired, _current())
        if added:
            problems.append(f"{len(added)} file(s) missing from .codex/")
        if removed:
            problems.append(f"{len(removed)} stale file(s) in .codex/")
        if changed:
            problems.append(f"{len(changed)} file(s) out of date in .codex/")
        if problems:
            print("Not up to date: " + "; ".join(problems) + ". Run without --check to fix.")
            sys.exit(1)
        print(f".codex/ harness is up to date ({len(desired)} file(s)).")
        return

    for name in SYNCED_DIRS + SYNCED_FILES + GENERATED_DIRS:
        target = CODEX_DIR / name
        if target.is_symlink() or target.is_file():
            target.unlink()
        elif target.is_dir():
            shutil.rmtree(target)

    for rel, content in desired.items():
        target = CODEX_DIR / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    print(f"Wrote {len(desired)} file(s) into .codex/ (rules/, agents/, skills/, coordinators.json, mcp-catalog.json).")


if __name__ == "__main__":
    main()
