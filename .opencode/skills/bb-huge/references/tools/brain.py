#!/usr/bin/env python3
"""Engagement brain CLI — the tool the `brain` skill routes to.

Read-mostly over the repo vault and the program workspaces, plus one append
operation (`record`) that writes a dated entry into a program's private vault
note. It never touches the portal, never contacts a target, and never decides
lifecycle — it assembles and records knowledge.

Subcommands:
  init                       ensure the real vault layout and per-program dirs exist
  status                     vault overview: programs with knowledge, note counts, hygiene summary
  brief <slug> --task <text> pre-flight briefing for a task on one program
  exhausted <slug>           dead ends recorded for one program
  record <slug> <status> <technique> <details>
                             append a dated entry to the program's vault note

Exit codes: 0 success, 1 usage error, 2 missing program or vault.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

# This tool lives inside the bb-huge skill (references/tools/), so the repo root
# is five levels up: tools -> references -> bb-huge -> skills -> .opencode -> root.
ROOT = Path(__file__).resolve().parents[5]
MEMORY = ROOT / "memory"
PROGRAMS = ROOT / "programs"

# The real vault layout. `memory/targets` and `memory/sessions` do not exist.
VAULT_DIRS = (
    "architecture", "decisions", "failures", "heuristics", "hunting", "lessons",
    "observations", "operations", "patterns", "playbooks", "programs", "research",
    "snippets", "techniques", "technologies", "tools", "platforms", "wiki",
)

STATUSES = ("confirmed", "partial", "exhausted", "blocked", "duplicate-risk", "chain-pending")
ENTRY_RE = re.compile(
    r"^-\s*(?P<date>\d{4}-\d{2}-\d{2})\s*\|\s*(?P<target>[^|]+)\|\s*(?P<surface>[^|]+)\|"
    r"\s*(?P<technique>[^|]+)\|\s*(?P<status>[^|]+)\|\s*(?P<evidence>[^|]+)\|"
    r"\s*(?P<next_action>.+?)\s*$"
)


def _run(*argv: str) -> tuple[int, str]:
    proc = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def program_slug(slug: str) -> str:
    slug = slug.strip().lower()
    if not slug:
        raise SystemExit("program slug is required")
    return slug


def program_notes_dir(slug: str) -> Path:
    return MEMORY / "programs" / slug


def program_note(slug: str) -> Path:
    """The primary per-program vault file."""
    return program_notes_dir(slug) / f"{slug}.md"


def workspace_notes(slug: str) -> Path:
    return PROGRAMS / slug / "notes.md"


def known_slugs() -> list[str]:
    slugs = set()
    if PROGRAMS.is_dir():
        slugs.update(p.name for p in PROGRAMS.iterdir() if p.is_dir() and not p.name.startswith("."))
    if (MEMORY / "programs").is_dir():
        slugs.update(p.name for p in (MEMORY / "programs").iterdir() if p.is_dir() and not p.name.startswith("."))
    return sorted(slugs)


def section(text: str, heading: str) -> str:
    """Extract a `## <heading>` section body from markdown."""
    pattern = re.compile(rf"^##\s+{re.escape(heading)}\s*$", re.MULTILINE)
    match = pattern.search(text)
    if not match:
        return ""
    rest = text[match.end():]
    nxt = re.search(r"^##\s+", rest, re.MULTILINE)
    return (rest[: nxt.start()] if nxt else rest).strip()


def bullets(block: str) -> list[str]:
    out = []
    for raw in block.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(("- ", "* ")):
            line = re.sub(r"^\[[ xX]\]\s*", "", line[2:]).strip()
            if line:
                out.append(line)
    return out


def cmd_init(args) -> int:
    created = []
    for name in VAULT_DIRS:
        path = MEMORY / name
        if not path.exists():
            path.mkdir(parents=True, exist_ok=True)
            created.append(str(path.relative_to(ROOT)))
    index = MEMORY / "MEMORY.md"
    if not index.exists():
        index.write_text(
            "# Engagement Brain — Master Index\n\n"
            "## Active Programs\n\n"
            "## Key Findings\n\n"
            "## Exhausted Areas (do not retry)\n\n"
            "## Active Investigation\n\n",
            encoding="utf-8",
        )
        created.append(str(index.relative_to(ROOT)))
    for slug in known_slugs():
        directory = program_notes_dir(slug)
        directory.mkdir(parents=True, exist_ok=True)
    print(f"Vault ready at {MEMORY.relative_to(ROOT)}/ ({len(VAULT_DIRS)} directories)")
    if created:
        print("Created: " + ", ".join(created))
    else:
        print("Nothing to create; layout already present.")
    return 0


def cmd_status(args) -> int:
    slugs = known_slugs()
    print(f"Vault: {MEMORY.relative_to(ROOT)}/   programs: {PROGRAMS.relative_to(ROOT)}/")
    print(f"Program workspaces: {len(slugs)}")
    rows = []
    for slug in slugs:
        notes = list(program_notes_dir(slug).rglob("*.md")) if program_notes_dir(slug).is_dir() else []
        workspace = workspace_notes(slug)
        dead = 0
        if workspace.is_file():
            dead = len(bullets(section(workspace.read_text(encoding="utf-8", errors="ignore"), "Dead ends")))
        rows.append((slug, len(notes), dead))
    width = max((len(r[0]) for r in rows), default=10)
    print(f"{'program'.ljust(width)}  notes  dead-ends")
    for slug, count, dead in rows:
        print(f"{slug.ljust(width)}  {count:>5}  {dead:>9}")
    code, out = _run(sys.executable, str(ROOT / "scripts" / "check_signal_hygiene.py"), "--json")
    if code in (0, 1):
        summary = json.loads(out).get("summary", {})
        print(f"\nSignal hygiene: {summary.get('errors', 0)} errors, {summary.get('warnings', 0)} warnings")
        for name, count in sorted(summary.get("by_code", {}).items()):
            print(f"  {name:28s} {count:>5}")
    else:
        print("\nSignal hygiene: checker unavailable")
    return 0


def cmd_brief(args) -> int:
    slug = program_slug(args.slug)
    task = (args.task or "").strip()
    if not task:
        print("brief requires --task", file=sys.stderr)
        return 1
    lines: list[str] = []
    lines.append(f"# Pre-flight brief — {slug}")
    lines.append(f"Task: {task}")

    note = program_note(slug)
    if note.is_file():
        body = note.read_text(encoding="utf-8", errors="ignore")
        lines.append("\n## Known program knowledge")
        lines.append(f"Source: {note.relative_to(ROOT)}")
        keep = []
        for heading in ("Surface notes", "Attack Surface", "Findings", "What to Try Next", "Dead ends"):
            block = section(body, heading)
            if block:
                keep.append(f"### {heading}\n{block}")
        lines.append("\n".join(keep) if keep else body[:1500].strip())
    else:
        lines.append("\n## Known program knowledge")
        lines.append(f"No per-program vault file yet at {note.relative_to(ROOT)}.")

    workspace = workspace_notes(slug)
    if workspace.is_file():
        body = workspace.read_text(encoding="utf-8", errors="ignore")
        for heading in ("Dead ends", "Priorities next session"):
            block = section(body, heading)
            if block:
                lines.append(f"\n## {heading} (workspace notes.md)")
                lines.append(block)

    code, out = _run(sys.executable, str(ROOT / "scripts" / "knowledge_recall.py"),
                     "--task", task, "--program", slug, "--limit", str(args.limit))
    lines.append(f"\n## Vault notes matching this task")
    if code == 0 and out.strip():
        lines.append(out.strip())
    else:
        lines.append("No vault note matched those terms.")

    code, out = _run(sys.executable, str(ROOT / "scripts" / "check_signal_hygiene.py"),
                     "--program", slug, "--json")
    if code in (0, 1):
        findings = json.loads(out).get("findings", [])
        if findings:
            lines.append("\n## Signal hygiene for this program (report, do not act)")
            for finding in findings[:20]:
                ident = finding.get("observation_id") or finding.get("hypothesis_id")
                kind = "obs" if finding.get("observation_id") else "hyp"
                lines.append(f"- [{finding['severity']}] {finding['code']} {kind}#{ident}: {finding['title'][:110]}")
            if len(findings) > 20:
                lines.append(f"- ... and {len(findings) - 20} more")
    print("\n".join(lines))
    return 0


def cmd_exhausted(args) -> int:
    slug = program_slug(args.slug)
    found = False
    workspace = workspace_notes(slug)
    if workspace.is_file():
        block = section(workspace.read_text(encoding="utf-8", errors="ignore"), "Dead ends")
        items = bullets(block)
        if items:
            found = True
            print(f"# Dead ends — {slug} (workspace notes.md)")
            for item in items:
                print(f"- {item}")
    directory = program_notes_dir(slug)
    if directory.is_dir():
        for path in sorted(directory.rglob("*.md")):
            text = path.read_text(encoding="utf-8", errors="ignore")
            for match in ENTRY_RE.finditer(text):
                if match.group("status") in ("exhausted", "blocked"):
                    found = True
                    print(f"- [{match.group('date')}] {match.group('surface')} — {match.group('technique')} "
                          f"(why: {match.group('evidence')})")
            if path.name == "dead-ends.md":
                for heading in re.findall(r"^##\s+(.+)$", text, re.MULTILINE):
                    if "EXHAUST" in heading.upper():
                        found = True
                        print(f"- [{path.relative_to(ROOT)}] {heading}")
    if not found:
        print(f"No dead ends recorded for {slug}.")
    return 0


def cmd_record(args) -> int:
    slug = program_slug(args.slug)
    status = args.status.strip().lower()
    if status not in STATUSES:
        print(f"status must be one of: {', '.join(STATUSES)}", file=sys.stderr)
        return 1
    technique = (args.technique or "").strip()
    if not technique:
        print("technique is required", file=sys.stderr)
        return 1
    details = (args.details or "").strip()
    surface = (args.surface or "not recorded").strip()
    evidence = (args.evidence or "not recorded").strip()
    next_action = (args.next_action or "not recorded").strip()
    if args.surface is None or args.evidence is None or args.next_action is None:
        print("Warning: surface / evidence / next-action not supplied; recorded as 'not recorded'.",
              file=sys.stderr)

    directory = program_notes_dir(slug)
    directory.mkdir(parents=True, exist_ok=True)
    note = program_note(slug)
    if not note.is_file():
        note.write_text(f"# {slug} — Program Memory\n\n## Knowledge log\n", encoding="utf-8")

    today = datetime.now(timezone.utc).date().isoformat()
    entry = (f"- {today} | {slug} | {surface} | {technique} | {status} | {evidence} | {next_action}")
    if details:
        entry += f"\n  - {details}"
    text = note.read_text(encoding="utf-8")
    if "## Knowledge log" not in text:
        text = text.rstrip() + "\n\n## Knowledge log\n"
    text = text.rstrip() + "\n" + entry + "\n"
    temporary = note.with_suffix(".md.tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(note)
    print(f"Recorded in {note.relative_to(ROOT)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="ensure the vault layout exists").set_defaults(func=cmd_init)
    sub.add_parser("status", help="vault overview").set_defaults(func=cmd_status)

    brief = sub.add_parser("brief", help="pre-flight briefing for a task")
    brief.add_argument("slug")
    brief.add_argument("--task", required=True)
    brief.add_argument("--limit", type=int, default=8)
    brief.set_defaults(func=cmd_brief)

    exhausted = sub.add_parser("exhausted", help="dead ends for one program")
    exhausted.add_argument("slug")
    exhausted.set_defaults(func=cmd_exhausted)

    record = sub.add_parser("record", help="append a dated entry to a program's vault note")
    record.add_argument("slug")
    record.add_argument("status", help="one of: " + ", ".join(STATUSES))
    record.add_argument("technique")
    record.add_argument("details", nargs="?", default="")
    record.add_argument("--surface")
    record.add_argument("--evidence")
    record.add_argument("--next-action", dest="next_action")
    record.set_defaults(func=cmd_record)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
