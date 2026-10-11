#!/usr/bin/env python3
"""Compatibility entry point for the canonical one-way harness synchronizer."""

import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).with_name("sync_harness.py")), run_name="__main__")
