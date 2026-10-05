#!/usr/bin/env python3
"""Synchronize all generated provider harnesses from .claude/."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

for name in ("sync_codex_harness.py", "sync_opencode_harness.py", "sync_copilot_harness.py"):
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / name), *sys.argv[1:]], cwd=ROOT)
    if result.returncode:
        raise SystemExit(result.returncode)
