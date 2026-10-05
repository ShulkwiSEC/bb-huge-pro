#!/usr/bin/env python3
"""Resolve the bb-huge repository from a Copilot MCP launcher symlink."""

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
os.execv(sys.executable, [sys.executable, str(REPO_ROOT / "scripts" / "run_bb_huge_mcp.py")])
