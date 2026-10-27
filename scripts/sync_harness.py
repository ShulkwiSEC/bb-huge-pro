#!/usr/bin/env python3
"""DEPRECATED — do not run. As of 2026-10-26, .claude/, .codex/, and .opencode/
are three independently hand-authored harnesses; none is generated from another
(see .claude/rules/harness-integrity.md). Running this would overwrite
hand-authored .codex/ and .opencode/ content with stale, regenerated output.
Kept for reference only (e.g. the TOML-generation logic when hand-authoring a
new Codex agent)."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

for name in ("sync_codex_harness.py", "sync_opencode_harness.py"):
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / name), *sys.argv[1:]], cwd=ROOT)
    if result.returncode:
        raise SystemExit(result.returncode)
