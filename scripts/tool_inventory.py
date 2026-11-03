#!/usr/bin/env python3
"""Inventory of bb-huge offensive tools: installed/missing + version.

For every tool in the harness tool-class map (profiles under
.opencode/skills/bb-huge/references/tools/profiles/ override class/binary when present): resolve the
binary with `command -v` semantics (shutil.which), cheaply probe its own
version flag (-version, -V, --version — failures ignored), and report.
Inventory is informational: always exits 0.

Usage:
  scripts/tool_inventory.py [--json] [--missing-only]
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

import tool_policy  # noqa: E402  (shared fixed tool list)

ROOT = SCRIPTS.parent
PROFILES_DIR = ROOT / ".opencode" / "skills" / "bb-huge" / "references" / "tools" / "profiles"
VERSION_FLAGS = ("-version", "-V", "--version")
VERSION_RE = re.compile(r"\d+\.\d+")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
PROBE_TIMEOUT = 6


def load_profile(tool):
    path = PROFILES_DIR / f"{tool}.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def probe_version(resolved_path):
    """Cheap version probe: first flag that exits 0 with a version-like line."""
    for flag in VERSION_FLAGS:
        try:
            proc = subprocess.run(
                [resolved_path, flag],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=PROBE_TIMEOUT,
            )
        except (subprocess.TimeoutExpired, OSError):
            continue
        if proc.returncode != 0:
            continue
        out = (proc.stdout or b"") + b"\n" + (proc.stderr or b"")
        text = ANSI_RE.sub("", out.decode("utf-8", errors="replace"))
        for line in text.splitlines():
            line = line.strip()
            if line and VERSION_RE.search(line) and len(line) <= 160:
                return line
    return None


def collect():
    entries = []
    for tool, fixed_class in tool_policy.TOOL_CLASSES.items():
        profile = load_profile(tool) or {}
        cls = profile.get("class", fixed_class)
        binary = profile.get("binary", tool)
        resolved = shutil.which(binary)
        version = probe_version(resolved) if resolved else None
        entries.append({
            "tool": tool,
            "class": cls,
            "binary": binary,
            "path": resolved,
            "installed": bool(resolved),
            "version": version,
        })
    return entries


def main(argv=None):
    ap = argparse.ArgumentParser(description="Report installed/missing bb-huge tools.")
    ap.add_argument("--json", action="store_true", help="JSON output")
    ap.add_argument("--missing-only", action="store_true", help="only missing tools")
    args = ap.parse_args(argv)

    entries = collect()
    if args.missing_only:
        entries = [e for e in entries if not e["installed"]]

    if args.json:
        print(json.dumps(entries, indent=2, ensure_ascii=False))
    else:
        if not entries:
            print("all tools installed")
        for e in entries:
            status = "ok     " if e["installed"] else "MISSING"
            path = e["path"] or "-"
            version = e["version"] or "-"
            print(
                f"{status} {e['tool']:<16} {e['class']:<20} {path:<45} {version}"
            )
    return 0  # informational inventory


if __name__ == "__main__":
    sys.exit(main())
