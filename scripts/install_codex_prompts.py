#!/usr/bin/env python3
"""Activate the repo's Codex custom prompts as live slash commands.

Codex reads custom prompts ONLY from the global `~/.codex/prompts/` directory (not
from a project-level `.codex/prompts/` — see https://learn.chatgpt.com/docs/custom-prompts).
This repo keeps the prompts under `.codex/prompts/` as the committed, version-tracked
source of truth; this script symlinks each into `~/.codex/prompts/` so Codex picks
them up as `/prompts:<name>`. Symlinks (not copies) keep the live command in sync
with repo edits. Idempotent — safe to re-run; run it after adding/editing a prompt.

    python3 scripts/install_codex_prompts.py            # link repo prompts -> ~/.codex/prompts/
    python3 scripts/install_codex_prompts.py --list     # show what would be linked
"""
import sys
from pathlib import Path

REPO_PROMPTS = Path(__file__).resolve().parent.parent / ".codex" / "prompts"
GLOBAL_PROMPTS = Path.home() / ".codex" / "prompts"


def prompt_files() -> list[Path]:
    # A prompt is a .md file that is not the ledger (*.log.md) or docs (README.md).
    return sorted(
        p for p in REPO_PROMPTS.glob("*.md")
        if not p.name.endswith(".log.md") and p.name != "README.md"
    )


def main() -> None:
    files = prompt_files()
    if "--list" in sys.argv:
        print(f"{len(files)} prompt(s) in {REPO_PROMPTS}:")
        for p in files:
            print(f"  /prompts:{p.stem}  <- {p.name}")
        return

    GLOBAL_PROMPTS.mkdir(parents=True, exist_ok=True)
    linked = []
    for src in files:
        dest = GLOBAL_PROMPTS / src.name
        if dest.is_symlink() and dest.resolve(strict=False) == src.resolve():
            linked.append(f"/prompts:{src.stem}")
            continue
        if dest.is_symlink() or dest.exists():
            raise FileExistsError(f"Refusing to replace existing prompt: {dest}")
        dest.symlink_to(src)
        linked.append(f"/prompts:{src.stem}")
    print(f"Linked {len(linked)} Codex prompt(s) into {GLOBAL_PROMPTS}: " + ", ".join(linked))
    print("Invoke in a Codex session with the slash menu, e.g. /prompts:self-improve")


if __name__ == "__main__":
    main()
