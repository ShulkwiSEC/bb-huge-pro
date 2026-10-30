#!/usr/bin/env python3
"""Remove dead relative skill links from canonical SKILL.md files.

Valid links are left alone. opencode's curated catalog may redirect them to the
canonical source during generation; links to skills that do not exist anywhere
are reduced to their label instead of remaining broken.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / ".opencode" / "skills"
MARKDOWN_LINK = re.compile(
    r"\[([^\]]+)]\(\.\./([a-zA-Z0-9_-]+)/SKILL\.md\)"
)
RELATIVE_PATH = re.compile(r"\.\./([a-zA-Z0-9_-]+)/SKILL\.md")


def skill_files(root: Path) -> list[Path]:
    return sorted(
        path / "SKILL.md"
        for path in root.iterdir()
        if path.is_dir() and not path.is_symlink() and (path / "SKILL.md").is_file()
    )


def repair_text(text: str, root: Path) -> tuple[str, int]:
    def markdown(match: re.Match[str]) -> str:
        nonlocal repaired
        if (root / match.group(2) / "SKILL.md").is_file():
            return match.group(0)
        repaired += 1
        return match.group(1)

    repaired = 0
    text = MARKDOWN_LINK.sub(markdown, text)

    def raw_path(match: re.Match[str]) -> str:
        nonlocal repaired
        if (root / match.group(1) / "SKILL.md").is_file():
            return match.group(0)
        repaired += 1
        return match.group(1)

    return RELATIVE_PATH.sub(raw_path, text), repaired


def rewrite_catalog_links(text: str, root: Path, materialized: set[str]) -> str:
    """Point valid-but-trimmed opencode links at the canonical skill source."""
    return RELATIVE_PATH.sub(
        lambda match: match.group(0)
        if match.group(1) in materialized or not (root / match.group(1) / "SKILL.md").is_file()
        else f"../../../.opencode/skills/{match.group(1)}/SKILL.md",
        text,
    )


def linked_skill_closure(root: Path, seeds: set[str]) -> set[str]:
    result, pending = set(seeds), list(seeds)
    while pending:
        path = root / pending.pop() / "SKILL.md"
        if not path.is_file():
            continue
        for target in RELATIVE_PATH.findall(path.read_text(errors="replace")):
            if target not in result and (root / target / "SKILL.md").is_file():
                result.add(target)
                pending.append(target)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report dead links without changing files")
    args = parser.parse_args()

    changed: list[tuple[Path, str, int]] = []
    for path in skill_files(SKILLS):
        original = path.read_text(errors="replace")
        repaired, count = repair_text(original, SKILLS)
        if count:
            changed.append((path, repaired, count))

    count = sum(item[2] for item in changed)
    if args.check:
        if changed:
            print(f"Found {count} dead skill link(s) in {len(changed)} file(s). Run without --check to fix.")
            raise SystemExit(1)
        print("Canonical skill links are valid.")
        return

    for path, repaired, _ in changed:
        path.write_text(repaired)
    print(f"Repaired {count} dead skill link(s) in {len(changed)} canonical file(s).")


if __name__ == "__main__":
    main()
