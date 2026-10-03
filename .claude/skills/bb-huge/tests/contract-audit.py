#!/usr/bin/env python3
"""Deterministic contract audit for bb-huge skill packages.

Usage: python tests/contract-audit.py /path/to/bb-huge
This complements (but does not replace) model pressure testing.
"""
from __future__ import annotations
import re, sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]).resolve()
fail: list[str] = []

skill_p = root / "SKILL.md"
if not skill_p.exists():
    print("FAIL: SKILL.md missing")
    raise SystemExit(1)
skill = skill_p.read_text(encoding="utf-8", errors="replace")

fm = re.match(r"^---\n(.*?)\n---\n", skill, re.S)
front = fm.group(1) if fm else ""
desc = re.search(r"^description:\s*(.+)$", front, re.M)
if not desc or not desc.group(1).startswith("Use when"):
    fail.append("frontmatter description is not trigger-first ('Use when...')")

for heading in ["## Operating contract", "## Hunt loop", "## Evidence ladder", "## Progressive disclosure"]:
    if heading not in skill:
        fail.append(f"missing {heading}")

for bad in ["Override it", "take the higher severity until confirmed otherwise", "do not stop until you find a high/critical"]:
    if bad.lower() in skill.lower():
        fail.append(f"unsafe/brittle main-skill phrase present: {bad}")

for rel in ["references/hunt-engine.md", "references/hypothesis-recipes.md", "tests/pressure-scenarios.md"]:
    if not (root / rel).exists():
        fail.append(f"missing integrated v3 module: {rel}")

recon_p = root / "references/bb-recon.md"
if recon_p.exists():
    recon = recon_p.read_text(encoding="utf-8", errors="replace").lower()
    if "stop breadth recon" not in recon and "stop recon" not in recon:
        fail.append("recon guidance lacks explicit early-stop / hypothesis handoff")
else:
    fail.append("references/bb-recon.md missing")

orch_p = root / "references/bb-orchestrator.md"
if orch_p.exists():
    orch = orch_p.read_text(encoding="utf-8", errors="replace").lower()
    if "take the higher severity until confirmed otherwise" in orch:
        fail.append("orchestrator still inflates severity on disagreement")

print(f"contract audit: {root}")
if fail:
    for item in fail:
        print(f"FAIL: {item}")
    print(f"RESULT: FAIL ({len(fail)} issue(s))")
    raise SystemExit(1)
print("RESULT: PASS")
