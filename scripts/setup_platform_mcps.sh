#!/usr/bin/env bash
# Download/refresh the vendored community bug-bounty platform MCP servers and
# pre-warm their dependencies. Third-party code lives under mcp_servers/.
# (third-party code, not vendored into our history).
#
# After running: set the tokens in .env (see .env.example) and flip the matching
# server to enabled in .mcp.json (opencode), .opencode/opencode.json (OpenCode), and
# .opencode/config.toml (opencode, uncomment the block). These are read-only intel servers;
# bb-huge never auto-submits externally.
set -euo pipefail
cd "$(dirname "$0")/../mcp_servers"

clone() {  # url dir
  if [ -d "$2" ]; then
    echo "== $2 already present"
  else
    echo "== cloning $2"
    git clone --depth 1 "$1" "$2"
  fi
}

download_archive() {  # github repo dir
  if [ -d "$2" ]; then
    echo "== $2 already present"
  else
    echo "== downloading $2"
    tmp_archive=$(mktemp)
    curl -fsSL "https://github.com/$1/archive/refs/heads/main.tar.gz" -o "$tmp_archive"
    mkdir "$2"
    tar --strip-components=1 -xzf "$tmp_archive" -C "$2"
  fi
}

clone https://github.com/sebastianolaru3008/yeswehack-mcp yeswehack-mcp
clone https://github.com/0x1337c0d3/Bugcrowd-MCP       bugcrowd-mcp
clone https://github.com/jdc94/mcp-intigriti-server    intigriti-mcp
# inspectiv-mcp is authored in-repo (mcp_servers/inspectiv-mcp) — no clone needed
download_archive PatrikFehrenbach/h1-brain             h1-brain

echo "== pre-warming YesWeHack deps (uv --locked)"
uv run --directory yeswehack-mcp --locked python -c "print('yeswehack deps ok')" </dev/null || \
  echo "!! yeswehack pre-warm failed — check uv is installed"
echo "== pre-warming Bugcrowd deps (mcp<2 pin)"
uv run --no-project --with 'mcp<2' --with httpx --with python-dotenv \
  python -c "print('bugcrowd deps ok')" </dev/null || \
  echo "!! bugcrowd pre-warm failed — check uv is installed"
echo "== pre-warming Intigriti deps (mcp<2 pin)"
uv run --no-project --with 'mcp<2' --with httpx --with pydantic \
  python -c "print('intigriti deps ok')" </dev/null || \
  echo "!! intigriti pre-warm failed — check uv is installed"
echo "== pre-warming H1 Brain deps"
uv run --directory h1-brain --no-project --with 'mcp<2' --with httpx \
  python -c "print('h1-brain deps ok')" </dev/null || \
  echo "!! h1-brain pre-warm failed — check uv is installed"

cat <<'NOTE'

Done. Next:
  1. Add tokens to .env or your shell rc (exported):
       H1_USERNAME=...                  H1_API_TOKEN=...  # or existing H1_MCP_TOKEN
       BUGCROWD_API_USERNAME=...  BUGCROWD_API_PASSWORD=...
       INTIGRITI_API_TOKEN=...             # Intigriti (required even to start)
       YWH_PAT=...                         # YesWeHack
  2. The servers ship ENABLED by default in .mcp.json / .opencode/opencode.json /
     .opencode/config.toml. Disable any you do not use to avoid startup errors.
  3. Restart the harness. Verify with:  python scripts/run_platform_mcp.py h1-brain
NOTE
