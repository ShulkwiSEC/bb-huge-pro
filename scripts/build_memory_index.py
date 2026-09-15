#!/usr/bin/env python3
"""Regenerate the auto-generated index sections of memory/MEMORY.md by
scanning the memory/ directory tree, and keep memory/writeups/own/ in sync
with memory/challenges/ (a symlink mirror, so it's one browsable collection
alongside memory/writeups/external/ without duplicating content). Run after
adding, renaming, or removing any memory note — don't hand-edit the index
yourself, it'll just get overwritten (and drift is exactly the problem this
replaces).

Also triggers build_graph_index.py, which rebuilds the graphify knowledge
graph over memory/ (see that script's docstring) — one command keeps both
the hand-authored MEMORY.md index and the derived graph in sync.

Usage: python3 scripts/build_memory_index.py
       python3 scripts/build_memory_index.py --check   # exit 1 if anything's stale
"""

import json
import os
import subprocess
import sys
from pathlib import Path

MEMORY_ROOT = Path(__file__).resolve().parent.parent / "memory"
INDEX_FILE = MEMORY_ROOT / "MEMORY.md"
MARKER = "<!-- AUTO-GENERATED INDEX"

CHALLENGES_ROOT = MEMORY_ROOT / "challenges"
OWN_WRITEUPS_ROOT = MEMORY_ROOT / "writeups" / "own"
KB_ROOT = MEMORY_ROOT / "kb"

# (section title, directory name, group by first-level subfolder, extensions to index)
SECTIONS = [
    ("Challenges Index", "challenges", True, (".md",)),
    ("Pattern Index", "patterns", True, (".md",)),
    ("Technique Index", "techniques", True, (".md",)),
    ("Technologies Index", "technologies", True, (".md",)),
    ("Wiki Index", "wiki", True, (".md",)),
    ("Writeups Index", "writeups", True, (".md",)),
    ("Playbook Index", "playbooks", False, (".md",)),
    ("Heuristics", "heuristics", False, (".md",)),
    ("Tool Knowledge", "tools", False, (".md",)),
    ("Snippets", "snippets", True, (".md", ".py", ".sh", ".yar", ".yara", ".js")),
    ("Datasets", "datasets", False, (".md", ".json", ".csv", ".txt")),
    ("Failures", "failures", False, (".md",)),
    ("Observations", "observations", False, (".md",)),
    ("Reasoning", "reasoning", False, (".md",)),
    ("Checklists", "checklists", False, (".md",)),
]


def title_for(path: Path) -> str:
    if path.suffix == ".md":
        for line in path.read_text(errors="replace").splitlines():
            line = line.strip()
            if line.startswith("# "):
                return line[2:].strip()
    return path.stem.replace("-", " ").replace("_", " ").title()


def link_for(path: Path) -> str:
    relative = path.relative_to(MEMORY_ROOT)
    # Obsidian resolves Markdown notes naturally without their suffix, but
    # non-Markdown attachments need the extension to remain addressable.
    return str(relative.with_suffix("")) if path.suffix == ".md" else str(relative)


def bullet(path: Path) -> str:
    return f"- [[{link_for(path)}|{title_for(path)}]]"


def collect(dir_name: str, grouped: bool, extensions: tuple[str, ...]) -> str:
    root = MEMORY_ROOT / dir_name
    if not root.exists():
        return "(none)"

    files = sorted(
        p for p in root.rglob("*")
        if p.is_file() and p.suffix in extensions and p.name != ".gitkeep"
    )
    if not files:
        return "(none)"

    if not grouped:
        return "\n".join(bullet(p) for p in files)

    groups: dict[str, list[Path]] = {}
    for p in files:
        rel_parts = p.relative_to(root).parts
        group = rel_parts[0] if len(rel_parts) > 1 else "(uncategorized)"
        groups.setdefault(group, []).append(p)

    blocks = [f"## {group}\n\n" + "\n".join(bullet(p) for p in groups[group]) for group in sorted(groups)]
    return "\n\n".join(blocks)


def collect_kb() -> str:
    """One line per ingested corpus (its hub INDEX), never per file — this is
    what lets the vault hold arbitrarily large corpora without bloating the
    top-level index. Deep contents stay queryable via graphify + each INDEX."""
    manifest = KB_ROOT / "manifest.json"
    if not manifest.is_file():
        return "(none)"
    try:
        data = json.loads(manifest.read_text())
    except json.JSONDecodeError:
        return "(none)"
    if not data:
        return "(none)"
    lines = []
    for slug in sorted(data):
        e = data[slug]
        index = KB_ROOT / slug / "INDEX.md"
        title = title_for(index) if index.is_file() else slug
        lines.append(
            f"- [[kb/{slug}/INDEX|{title}]] — {e.get('file_count', '?')} notes; "
            f"{e.get('url', '')} @ {str(e.get('commit', ''))[:12]} "
            f"(license: {e.get('license', '?')}; ingested {e.get('ingested_at', '?')})"
        )
    return "\n".join(lines)


def build_index() -> str:
    lines = [
        f"{MARKER} — do not hand-edit below this line.",
        "     Run `python3 scripts/build_memory_index.py` after adding/removing notes. -->",
    ]
    for title, dir_name, grouped, extensions in SECTIONS:
        lines.append(f"\n# {title}\n\n{collect(dir_name, grouped, extensions)}\n\n---")
    lines.append(f"\n# Knowledge Bases\n\n{collect_kb()}\n\n---")
    return "\n".join(lines).rstrip() + "\n"


def missing_writeup_symlinks() -> list[Path]:
    """memory/challenges/<event>/<name>.md writeups with no mirror yet at
    memory/writeups/own/<event>/<name>.md."""
    if not CHALLENGES_ROOT.exists():
        return []
    missing = []
    for writeup in CHALLENGES_ROOT.rglob("*.md"):
        link = OWN_WRITEUPS_ROOT / writeup.relative_to(CHALLENGES_ROOT)
        if not link.is_symlink() and not link.exists():
            missing.append(writeup)
    return missing


def broken_writeup_symlinks() -> list[Path]:
    """Mirrors under memory/writeups/own/ whose source writeup is gone —
    e.g. after a challenge folder was deleted with the vault-writeup scope."""
    if not OWN_WRITEUPS_ROOT.exists():
        return []
    return [p for p in OWN_WRITEUPS_ROOT.rglob("*") if p.is_symlink() and not p.exists()]


def sync_writeup_symlinks() -> tuple[list[Path], list[Path]]:
    """Create missing mirrors, prune broken ones. Idempotent — safe to run
    every time; a no-op once everything's already in sync."""
    linked = []
    for writeup in missing_writeup_symlinks():
        rel = writeup.relative_to(CHALLENGES_ROOT)
        link = OWN_WRITEUPS_ROOT / rel
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(os.path.relpath(writeup, link.parent))
        linked.append(rel)

    pruned = []
    for link in broken_writeup_symlinks():
        link.unlink()
        pruned.append(link.relative_to(OWN_WRITEUPS_ROOT))

    return linked, pruned


def main() -> None:
    missing = missing_writeup_symlinks()
    broken = broken_writeup_symlinks()

    if "--check" in sys.argv:
        problems = []
        if missing:
            problems.append(f"{len(missing)} writeup(s) missing a memory/writeups/own/ symlink")
        if broken:
            problems.append(f"{len(broken)} broken memory/writeups/own/ symlink(s)")

        text = INDEX_FILE.read_text()
        head = text.split(MARKER, 1)[0].rstrip()
        new_text = head + "\n\n" + build_index()
        if new_text != text:
            problems.append("memory/MEMORY.md index is stale")

        if problems:
            print("Not up to date: " + "; ".join(problems) + ". Run without --check to fix.")
            sys.exit(1)
        print("memory/MEMORY.md index and writeup symlinks are up to date.")
        return

    linked, pruned = sync_writeup_symlinks()
    if linked:
        print(f"Linked {len(linked)} writeup(s) into memory/writeups/own/: " + ", ".join(str(p) for p in linked))
    if pruned:
        print(f"Pruned {len(pruned)} broken symlink(s) from memory/writeups/own/: " + ", ".join(str(p) for p in pruned))

    text = INDEX_FILE.read_text()
    head = text.split(MARKER, 1)[0].rstrip()
    new_text = head + "\n\n" + build_index()
    INDEX_FILE.write_text(new_text)
    print(f"Rebuilt {INDEX_FILE.relative_to(INDEX_FILE.parent.parent)}")

    subprocess.run([sys.executable, str(Path(__file__).parent / "build_graph_index.py")], check=False)


if __name__ == "__main__":
    main()
