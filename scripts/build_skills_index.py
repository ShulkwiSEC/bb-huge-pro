#!/usr/bin/env python3
"""Regenerate memory/SKILLs.md, an index of every skill under .claude/skills/
— both the ones built for oh-my-ctf itself and any installed from a
marketplace — from each skill's own SKILL.md frontmatter. Not hand-maintained.

Also keeps memory/skills/<name>/SKILL.md in sync as individual file symlinks
back to .claude/skills/<name>/SKILL.md — the same per-file mirror pattern
build_memory_index.py uses for memory/writeups/own/. A single directory-level
symlink (memory/skills -> .claude/skills) was tried first and broke inside
Obsidian ("folder already exists" — some Obsidian operations try to manage
that path as a real directory and collide with the symlink already there);
per-file symlinks inside a real directory don't have that problem.

Also keeps .agents/skills/<name> in sync as directory-level symlinks back to
.claude/skills/<name> for every skill that ISN'T already a marketplace skill
sourced from .agents/skills/ in the other direction (i.e. every repo-native
skill this project wrote itself: write-writeup, the ctf-* category skills,
etc.). This is Codex's own native skill-discovery convention — confirmed
live 2026-08-15 (see docs/references/providers/codex-sdk.md): Codex proactively
matches and loads a SKILL.md under <repo>/.agents/skills/<name>/ with no
prompting needed, the same way Claude's skills="all" works, but it does NOT
look under .claude/skills/ on its own. Marketplace skills already live under
.agents/skills/ for the opposite reason (skills.md's convention), so this
only ever creates the missing repo-native half — no Obsidian directory-symlink
caveat here (unlike memory/skills/ below), since .agents/skills/ isn't an
Obsidian vault, so directory-level symlinks are fine.

Not wired into build_memory_index.py's "run after any memory change"
convention: skills change on a different cadence (installing/removing a
marketplace skill, not a solve), so this is its own command, run by hand
when that happens.

Usage: python3 scripts/build_skills_index.py
       python3 scripts/build_skills_index.py --check   # exit 1 if anything's stale
"""

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_ROOT = REPO_ROOT / ".claude" / "skills"
MIRROR_ROOT = REPO_ROOT / "memory" / "skills"
AGENTS_SKILLS_ROOT = REPO_ROOT / ".agents" / "skills"
INDEX_FILE = REPO_ROOT / "memory" / "SKILLs.md"


def parse_frontmatter(path: Path) -> dict[str, str]:
    """Flat top-level `key: value` pairs only — nested blocks (e.g. under
    `metadata:`) are skipped, none of the fields we index live there."""
    text = path.read_text(errors="replace")
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    fields: dict[str, str] = {}
    for line in text[3:end].splitlines():
        if not line or line[0] in " \t#" or ":" not in line:
            continue
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


def discover_skills() -> list[dict[str, str]]:
    if not SKILLS_ROOT.exists():
        return []
    skills = []
    for entry in sorted(SKILLS_ROOT.iterdir()):
        skill_md = entry / "SKILL.md"
        if not entry.is_dir() or not skill_md.is_file():
            continue
        fields = parse_frontmatter(skill_md)
        skills.append(
            {
                "dir": entry.name,
                "name": fields.get("name", entry.name),
                "description": fields.get("description", ""),
                "version": fields.get("version", ""),
            }
        )
    return skills


def missing_skill_symlinks(skills: list[dict[str, str]]) -> list[str]:
    missing = []
    for s in skills:
        link = MIRROR_ROOT / s["dir"] / "SKILL.md"
        if not link.is_symlink() and not link.exists():
            missing.append(s["dir"])
    return missing


def broken_skill_symlinks() -> list[Path]:
    if not MIRROR_ROOT.exists():
        return []
    return [p for p in MIRROR_ROOT.rglob("*") if p.is_symlink() and not p.exists()]


def sync_skill_symlinks(skills: list[dict[str, str]]) -> tuple[list[str], list[Path]]:
    """Create missing mirrors, prune broken ones. Idempotent."""
    linked = []
    for dir_name in missing_skill_symlinks(skills):
        source = SKILLS_ROOT / dir_name / "SKILL.md"
        link = MIRROR_ROOT / dir_name / "SKILL.md"
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(os.path.relpath(source, link.parent))
        linked.append(dir_name)

    pruned = []
    for link in broken_skill_symlinks():
        link.unlink()
        pruned.append(link.relative_to(MIRROR_ROOT))

    return linked, pruned


def missing_agents_skill_links(skills: list[dict[str, str]]) -> list[str]:
    missing = []
    for s in skills:
        source = SKILLS_ROOT / s["dir"]
        if source.is_symlink():
            continue  # already a marketplace mirror sourced from .agents/skills/
        link = AGENTS_SKILLS_ROOT / s["dir"]
        if not link.is_symlink() and not link.exists():
            missing.append(s["dir"])
    return missing


def broken_agents_skill_links() -> list[Path]:
    if not AGENTS_SKILLS_ROOT.exists():
        return []
    return [p for p in AGENTS_SKILLS_ROOT.iterdir() if p.is_symlink() and not p.exists()]


def sync_agents_skill_links(skills: list[dict[str, str]]) -> tuple[list[str], list[Path]]:
    """Create missing Codex-discovery mirrors, prune broken ones. Idempotent."""
    linked = []
    for dir_name in missing_agents_skill_links(skills):
        source = SKILLS_ROOT / dir_name
        link = AGENTS_SKILLS_ROOT / dir_name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(os.path.relpath(source, link.parent))
        linked.append(dir_name)

    pruned = []
    for link in broken_agents_skill_links():
        link.unlink()
        pruned.append(link.relative_to(AGENTS_SKILLS_ROOT))

    return linked, pruned


def build_index(skills: list[dict[str, str]]) -> str:
    lines = [
        "# Skills",
        "",
        "Every skill available to an agent in this project — the ones built for "
        "oh-my-ctf itself and any installed from a marketplace — indexed from "
        "`.claude/skills/`'s own `SKILL.md` frontmatter. `memory/skills/<name>/SKILL.md` "
        "mirrors `.claude/skills/<name>/SKILL.md` as an individual symlink (not one "
        "directory-level symlink — Obsidian doesn't handle that cleanly), so this "
        "always reflects what's actually installed, not a separate list to keep in "
        "sync by hand.",
        "",
        "Regenerate with `python3 scripts/build_skills_index.py` after "
        "installing, removing, or editing a skill — not automatic, run it "
        "yourself when that happens.",
        "",
        "---",
        "",
    ]
    for s in skills:
        lines.append(f"## [[skills/{s['dir']}/SKILL|{s['name']}]]")
        lines.append("")
        lines.append(f"- **Directory:** `.claude/skills/{s['dir']}/`")
        if s["version"]:
            lines.append(f"- **Version:** {s['version']}")
        lines.append("")
        lines.append(s["description"] or "*(no description)*")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    skills = discover_skills()
    new_text = build_index(skills)

    if "--check" in sys.argv:
        problems = []
        missing = missing_skill_symlinks(skills)
        broken = broken_skill_symlinks()
        agents_missing = missing_agents_skill_links(skills)
        agents_broken = broken_agents_skill_links()
        if missing:
            problems.append(f"{len(missing)} skill(s) missing a memory/skills/ symlink")
        if broken:
            problems.append(f"{len(broken)} broken memory/skills/ symlink(s)")
        if agents_missing:
            problems.append(f"{len(agents_missing)} skill(s) missing a .agents/skills/ symlink")
        if agents_broken:
            problems.append(f"{len(agents_broken)} broken .agents/skills/ symlink(s)")
        current = INDEX_FILE.read_text() if INDEX_FILE.exists() else None
        if current != new_text:
            problems.append("memory/SKILLs.md is stale")
        if problems:
            print("Not up to date: " + "; ".join(problems) + ". Run without --check to fix.")
            sys.exit(1)
        print(f"memory/SKILLs.md and its symlinks are up to date ({len(skills)} skill(s)).")
        return

    linked, pruned = sync_skill_symlinks(skills)
    if linked:
        print(f"Linked {len(linked)} skill(s) into memory/skills/: " + ", ".join(linked))
    if pruned:
        print(f"Pruned {len(pruned)} broken symlink(s) from memory/skills/: " + ", ".join(str(p) for p in pruned))

    agents_linked, agents_pruned = sync_agents_skill_links(skills)
    if agents_linked:
        print(f"Linked {len(agents_linked)} skill(s) into .agents/skills/: " + ", ".join(agents_linked))
    if agents_pruned:
        print(f"Pruned {len(agents_pruned)} broken symlink(s) from .agents/skills/: " + ", ".join(str(p) for p in agents_pruned))

    INDEX_FILE.write_text(new_text)
    print(f"Rebuilt memory/SKILLs.md — indexed {len(skills)} skill(s).")


if __name__ == "__main__":
    main()
