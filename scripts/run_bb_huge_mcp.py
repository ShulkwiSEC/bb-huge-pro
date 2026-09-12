#!/usr/bin/env python3
"""Start the bb-huge MCP bridge with repository-local environment settings."""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)
os.chdir(ROOT)
os.execv(sys.executable, [sys.executable, str(ROOT / "mcp_server.py")])
