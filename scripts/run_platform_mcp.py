#!/usr/bin/env python3
"""Launch a vendored community bug-bounty platform MCP server with the repo `.env`
loaded, so all three harnesses (Claude/Codex/OpenCode) start it the same way and
tokens never live in a tracked config file.

Usage: run_platform_mcp.py <h1-brain|bugcrowd|yeswehack|intigriti|inspectiv>

Download/clone the servers first with scripts/setup_platform_mcps.sh. These are
third-party, read-only intel servers — bb-huge never auto-submits externally.
"""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)

# Each entry is the exact verified launch command. Bugcrowd's repo pins FastMCP>=2
# but imports the mcp-v1 bundled path, so we run it with `mcp<2` and no project deps;
# YesWeHack ships a uv.lock, so we run it --locked.
SERVERS = {
    "h1-brain": [
        "uv", "run", "--directory", str(ROOT / "mcp_servers" / "h1-brain"),
        "--no-project", "--with", "mcp<2", "--with", "httpx", "python", "server.py",
    ],
    "yeswehack": [
        "uv", "run", "--directory", str(ROOT / "mcp_servers" / "yeswehack-mcp"),
        "--locked", "server.py",
    ],
    "bugcrowd": [
        "uv", "run", "--no-project",
        "--with", "mcp<2", "--with", "httpx", "--with", "python-dotenv",
        "python", str(ROOT / "mcp_servers" / "bugcrowd-mcp" / "server.py"),
    ],
    "intigriti": [
        "uv", "run", "--no-project",
        "--with", "mcp<2", "--with", "httpx", "--with", "pydantic",
        "python", str(ROOT / "mcp_servers" / "intigriti-mcp" / "server.py"),
    ],
    # In-repo server (authored here, not a third-party clone). Reads
    # INSPECTIV_API_TOKEN from .env; API: api.bounty.inspectiv.com (Token auth).
    "inspectiv": [
        "uv", "run", "--no-project",
        "--with", "mcp<2", "--with", "httpx", "--with", "pydantic",
        "python", str(ROOT / "mcp_servers" / "inspectiv-mcp" / "server.py"),
    ],
    # In-repo server (authored here). Drives a real, non-headless Chromium
    # (Playwright) through postimages.cc's own upload form for PoC media.
    # headless=False is load-bearing: postimages.cc's upload endpoint
    # returns its real "Browser uploads only" 403 for a headless Chromium
    # even with navigator.webdriver hidden — confirmed live; the identical
    # flow headed gets a clean 200. xvfb-run gives it a virtual display
    # when the host has none (safe even if one already exists). Falls back
    # to Imgur (plain httpx, IMGUR_CLIENT_ID) if postimages.cc still fails.
    # Needs `playwright install chromium` + the `xvfb`/`Xvfb` package once,
    # and POSTIMAGES_EMAIL/POSTIMAGES_PASSWORD/POSTIMAGES_GALLERY.
    "postimages": [
        "xvfb-run", "-a",
        "uv", "run", "--no-project",
        "--with", "mcp<2", "--with", "playwright", "--with", "beautifulsoup4",
        "--with", "lxml", "--with", "httpx",
        "python", str(ROOT / "mcp_servers" / "postimages-mcp" / "server.py"),
    ],
}


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in SERVERS:
        sys.exit(f"usage: {Path(sys.argv[0]).name} <{'|'.join(SERVERS)}>")
    name = sys.argv[1]
    server_dir = ROOT / "mcp_servers" / (name if name == "h1-brain" else f"{name}-mcp")
    if not server_dir.is_dir():
        sys.exit(
            f"error: {server_dir} not found — run scripts/setup_platform_mcps.sh first."
        )
    if name == "h1-brain" and not os.environ.get("H1_API_TOKEN"):
        os.environ["H1_API_TOKEN"] = os.environ.get("H1_MCP_TOKEN", "")
    os.chdir(ROOT)
    os.execvp(SERVERS[name][0], SERVERS[name])


if __name__ == "__main__":
    main()
