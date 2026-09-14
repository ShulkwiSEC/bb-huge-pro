#!/usr/bin/env bash
# Clone/refresh the vendored community bug-bounty platform MCP servers and pre-warm
# their dependencies. The clones live under mcp_servers/*-mcp/ and are gitignored
# (third-party code, not vendored into our history).
#
# After running: set the tokens in .env (see .env.example) and flip the matching
# server to enabled in .mcp.json (Claude), .opencode/opencode.json (OpenCode), and
# .codex/config.toml (Codex, uncomment the block). These are read-only intel servers;
# bb-huge never auto-submits externally.
set -euo pipefail
cd "$(dirname "$0")/../mcp_servers"

clone() {  # url dir
  if [ -d "$2/.git" ]; then
    echo "== $2 already cloned (git -C $2 pull to update)"
  else
    echo "== cloning $2"
    git clone --depth 1 "$1" "$2"
  fi
}

clone https://github.com/sebastianolaru3008/yeswehack-mcp yeswehack-mcp
clone https://github.com/0x1337c0d3/Bugcrowd-MCP       bugcrowd-mcp

echo "== pre-warming YesWeHack deps (uv --locked)"
uv run --directory yeswehack-mcp --locked python -c "print('yeswehack deps ok')" </dev/null || \
  echo "!! yeswehack pre-warm failed — check uv is installed"
echo "== pre-warming Bugcrowd deps (mcp<2 pin)"
uv run --no-project --with 'mcp<2' --with httpx --with python-dotenv \
  python -c "print('bugcrowd deps ok')" </dev/null || \
  echo "!! bugcrowd pre-warm failed — check uv is installed"

cat <<'NOTE'

Done. Next:
  1. Add tokens to .env:  YWH_PAT=...  BUGCROWD_API_USERNAME=...  BUGCROWD_API_PASSWORD=...
  2. Enable the server(s): set "enabled": true in .mcp.json and .opencode/opencode.json,
     and uncomment the [mcp_servers.*] block in .codex/config.toml.
  3. Restart the harness. Verify with:  python scripts/run_platform_mcp.py yeswehack
NOTE
