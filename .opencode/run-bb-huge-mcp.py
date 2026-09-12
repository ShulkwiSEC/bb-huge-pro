#!/usr/bin/env python3
"""Workspace-stable entry point for the shared bb-huge MCP launcher."""

import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
runpy.run_path(ROOT / "scripts" / "run_bb_huge_mcp.py", run_name="__main__")
