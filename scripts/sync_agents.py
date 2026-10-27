#!/usr/bin/env python3
"""DEPRECATED — do not run. See sync_harness.py's docstring: as of 2026-10-26
the three provider harnesses are independently hand-authored, not generated."""

import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).with_name("sync_harness.py")), run_name="__main__")
