#!/usr/bin/env python3
"""Regenerate .opencode/{rules,agents,skills}/ from the canonical .claude/
 originals, rewriting .claude/ path references to .opencode/.

Copies as independent bytes (not symlinks) because .opencode/ rules must
self-reference .opencode/ paths, not .claude/ paths. Agent frontmatter
has the ``tools:`` line stripped because OpenCode expects it to be an
object or absent, not a bare string.

Two files (harness-integrity.md, skills.md) are copied verbatim because
they explicitly compare both .claude/ and .opencode/ namespaces by name.

Usage:
    python3 scripts/sync_opencode_harness.py
    python3 scripts/sync_opencode_harness.py --check   # exit 1 if stale
"""

import re
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CLAUDE_DIR = REPO_ROOT / ".claude"
OPENCODE_DIR = REPO_ROOT / ".opencode"

_VERBATIM_FILES = {"harness-integrity.md", "skills.md"}

_AGENT_FRONTMATTER_RE = re.compile(
    r"^(tools:\s*\S[^\n]*\n)", re.MULTILINE
)


def _rewrite_content(text: str, *, verbatim: bool = False) -> str:
    """Rewrite .claude/ path references to .opencode/ unless verbatim."""
    if verbatim:
        return text
    text = re.sub(r"\.claude/rules/", ".opencode/rules/", text)
    text = re.sub(r"\.claude/agents/", ".opencode/agents/", text)
    text = re.sub(r"\.claude/skills/", ".opencode/skills/", text)
    text = re.sub(r"\.claude/settings\.json", ".opencode/opencode.json", text)
    # OpenCode exposes MCP tools as <server>_<tool>. Our platform tools
    # already include the platform in their canonical names.
    text = re.sub(
        r"\b(ctfd|rctf|flagyard|cyberxbytes)_(fetch|get|unlock|submit)",
        r"\1_\1_\2",
        text,
    )
    text = re.sub(
        r"\bask_user_question\b",
        "oh_my_ctf_dashboard_ask_user_question",
        text,
    )
    return text


def _rewrite_agent(text: str) -> str:
    """Strip invalid ``tools:`` frontmatter and rewrite paths."""
    text = _AGENT_FRONTMATTER_RE.sub("", text)
    return _rewrite_content(text)


def _sync_dir(
    src: Path,
    dst: Path,
    *,
    rewriter=None,
    verbatim_files: set[str] | None = None,
) -> list[str]:
    """Copy src → dst as independent files, applying rewriter. Returns diff."""
    verbatim_files = verbatim_files or set()
    dst.mkdir(parents=True, exist_ok=True)
    changes: list[str] = []

    for src_file in sorted(src.rglob("*")):
        if not src_file.is_file() or "__pycache__" in src_file.parts or src_file.suffix == ".pyc":
            continue
        rel = src_file.relative_to(src)
        dst_file = dst / rel
        try:
            content = src_file.read_text()
        except UnicodeDecodeError:
            # Binary file — copy as-is
            if not dst_file.exists() or dst_file.read_bytes() != src_file.read_bytes():
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                dst_file.write_bytes(src_file.read_bytes())
                changes.append(str(rel))
            continue

        if rel.name in verbatim_files:
            new_content = content
        elif rewriter:
            new_content = rewriter(content)
        else:
            new_content = _rewrite_content(content)

        if dst_file.exists() and dst_file.read_text() == new_content:
            continue
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        dst_file.write_text(new_content)
        changes.append(str(rel))

    return changes


def _check_staleness() -> list[str]:
    """Verify .opencode/ is in sync with .claude/."""
    problems: list[str] = []
    if any(OPENCODE_DIR.rglob("*.pyc")):
        problems.append("generated Python cache files present")

    # Check rules
    src_rules = CLAUDE_DIR / "rules"
    dst_rules = OPENCODE_DIR / "rules"
    if src_rules.is_dir() and dst_rules.is_dir():
        for src_file in sorted(src_rules.rglob("*.md")):
            rel = src_file.relative_to(src_rules)
            dst_file = dst_rules / rel
            if not dst_file.exists():
                problems.append(f"rules/{rel} missing in .opencode/")
            else:
                content = src_file.read_text()
                verbatim = rel.name in _VERBATIM_FILES
                expected = content if verbatim else _rewrite_content(content)
                try:
                    if dst_file.read_text() != expected:
                        problems.append(f"rules/{rel} stale")
                except UnicodeDecodeError:
                    problems.append(f"rules/{rel} binary mismatch")

    # Check agents — must be independent copies (not symlinks) with tools: stripped
    src_agents = CLAUDE_DIR / "agents"
    dst_agents = OPENCODE_DIR / "agents"
    if src_agents.is_dir() and dst_agents.is_dir():
        for src_file in sorted(src_agents.rglob("*.md")):
            rel = src_file.relative_to(src_agents)
            dst_file = dst_agents / rel
            if not dst_file.exists():
                problems.append(f"agents/{rel} missing in .opencode/")
            elif dst_file.is_symlink():
                problems.append(f"agents/{rel} is a symlink (should be a copy)")
            else:
                content = src_file.read_text()
                expected = _rewrite_agent(content)
                if dst_file.read_text() != expected:
                    problems.append(f"agents/{rel} stale")

    # Check required files
    for name in ("opencode.json", "context.md"):
        path = OPENCODE_DIR / name
        if not path.is_file():
            problems.append(f".opencode/{name} missing")

    return problems


def main() -> None:
    if "--check" in sys.argv:
        problems = _check_staleness()
        if problems:
            print(
                "Not up to date: " + "; ".join(problems)
                + ". Run without --check to fix."
            )
            sys.exit(1)
        print(".opencode/ harness is up to date.")
        return

    for cache in OPENCODE_DIR.rglob("__pycache__"):
        shutil.rmtree(cache)

    # Sync rules
    src_rules = CLAUDE_DIR / "rules"
    if src_rules.is_dir():
        changed = _sync_dir(
            src_rules, OPENCODE_DIR / "rules", verbatim_files=_VERBATIM_FILES
        )
        if changed:
            print(f"rules: updated {len(changed)} files")

    # Sync agents (with tools: stripping and path rewriting)
    src_agents = CLAUDE_DIR / "agents"
    if src_agents.is_dir():
        # Remove any stale symlinks
        dst_agents = OPENCODE_DIR / "agents"
        dst_agents.mkdir(parents=True, exist_ok=True)
        for entry in dst_agents.iterdir():
            if entry.is_symlink():
                entry.unlink()

        changed = _sync_dir(src_agents, dst_agents, rewriter=_rewrite_agent)
        if changed:
            print(f"agents: updated {len(changed)} files")

    # Sync skills
    src_skills = CLAUDE_DIR / "skills"
    if src_skills.is_dir():
        changed = _sync_dir(src_skills, OPENCODE_DIR / "skills")
        if changed:
            print(f"skills: updated {len(changed)} files")

    coordinator_source = CLAUDE_DIR / "coordinators.json"
    if coordinator_source.is_file():
        (OPENCODE_DIR / "coordinators.json").write_bytes(coordinator_source.read_bytes())

    # Verify required files
    for name in ("opencode.json", "context.md"):
        path = OPENCODE_DIR / name
        if not path.is_file():
            print(f"Warning: .opencode/{name} does not exist — create it manually.")

    print(".opencode/ harness updated.")


if __name__ == "__main__":
    main()
