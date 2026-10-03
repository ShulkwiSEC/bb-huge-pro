#!/usr/bin/env python3
"""Static integrity checks for the bb-huge skill package.

This does not replace model pressure testing; it catches packaging and instruction-shape regressions
that are mechanical enough to validate deterministically.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "SKILL.md"
text = SKILL.read_text(encoding="utf-8")
errors: list[str] = []
warnings: list[str] = []

m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
if not m:
    errors.append("SKILL.md is missing YAML frontmatter")
    front = ""
else:
    front = m.group(1)
    if len(front) > 1024:
        errors.append(f"frontmatter is {len(front)} chars; max is 1024")
    name_m = re.search(r"^name:\s*(.+)$", front, re.M)
    desc_m = re.search(r"^description:\s*(.+)$", front, re.M)
    if not name_m or not re.fullmatch(r"[A-Za-z0-9-]+", name_m.group(1).strip()):
        errors.append("name must contain only letters, numbers, and hyphens")
    if not desc_m or not desc_m.group(1).strip().startswith("Use when"):
        errors.append("description must start with 'Use when'")

required = [
    "## Operating contract",
    "## Hunt loop",
    "## Evidence ladder",
    "## Progressive disclosure",
    "## Failure corrections",
    "## Minimal continuity",
]
for section in required:
    if section not in text:
        errors.append(f"missing required section: {section}")

banned = {
    "override it": "instruction that tries to override higher-level safeguards",
    "take the higher severity until confirmed otherwise": "severity inflation rule",
    "do not stop until you find a high/critical": "terminal-objective pressure pattern",
}
for needle, reason in banned.items():
    if needle.lower() in text.lower():
        errors.append(f"SKILL.md contains banned pattern ({reason}): {needle!r}")

for rel in [
    "context/HUNTING_CORE.md",
    "references/hunt-engine.md",
    "references/hypothesis-recipes.md",
    "references/research-synthesis.md",
    "tests/pressure-scenarios.md",
]:
    if not (ROOT / rel).exists():
        errors.append(f"missing required package file: {rel}")

words = len(re.findall(r"\b\w+[\w'-]*\b", text))
if words > 1500:
    warnings.append(f"SKILL.md is {words} words; consider moving more detail to references")

# Detect references to package-local markdown files and flag missing ones.
for raw in re.findall(r"`((?:core|context|references|tests)/[^`]+?\.md)`", text):
    if not (ROOT / raw).exists():
        errors.append(f"SKILL.md references missing local file: {raw}")

print(f"bb-huge static validation: {words} words in SKILL.md")
for w in warnings:
    print(f"WARN: {w}")
for e in errors:
    print(f"ERROR: {e}")
if errors:
    sys.exit(1)
print("PASS")
