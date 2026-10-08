#!/usr/bin/env bash
# Wire the Inspectiv MCP server + skill into a local Hermes Agent install.
# Idempotent: safe to re-run. No secrets are printed.
#
# What it does:
#   1. Ensures INSPECTIV_API_TOKEN is in ~/.hermes/.env (copied from the repo .env)
#   2. Merges mcp_servers.inspectiv into ~/.hermes/config.yaml (text-safe, preserves comments)
#   3. Installs the inspectiv-bugbounty skill into ~/.hermes/skills/
#   4. Optionally verifies with `hermes mcp test inspectiv`
#
# Requires: Hermes Agent installed (https://hermes-agent.nousresearch.com) and `uv`.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVER_PY="$(cd "$SCRIPT_DIR/.." && pwd)/server.py"
SKILL_SRC="$SCRIPT_DIR/skill"
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
HERMES_ENV="$HERMES_HOME/.env"
HERMES_CONFIG="$HERMES_HOME/config.yaml"
HERMES_SKILLS="$HERMES_HOME/skills"

die() { echo "error: $*" >&2; exit 1; }

[ -f "$SERVER_PY" ] || die "server.py not found next to this script"
command -v uv >/dev/null 2>&1 || die "uv not found on PATH (brew install uv / curl -LsSf https://astral.sh/uv/install.sh | sh)"
UV_BIN="$(command -v uv)"

if ! command -v hermes >/dev/null 2>&1 && [ ! -x "$HERMES_HOME/hermes-agent/venv/bin/hermes" ]; then
  echo "Hermes Agent is not installed."
  echo "  Install it first:  curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash"
  echo "  (then re-run this script)"
  exit 1
fi

# ── 1. Token → ~/.hermes/.env ────────────────────────────────────────────────
TOKEN=""
REPO_ENV="$SCRIPT_DIR/../../../.env"
[ -f "$REPO_ENV" ] && TOKEN="$(grep -E '^INSPECTIV_API_TOKEN=' "$REPO_ENV" | head -1 | cut -d= -f2- | tr -d '"' | tr -d ' ')"
[ -z "$TOKEN" ] && [ -n "${INSPECTIV_API_TOKEN:-}" ] && TOKEN="$INSPECTIV_API_TOKEN"
[ -n "$TOKEN" ] || die "no INSPECTIV_API_TOKEN found (repo .env or environment)"

mkdir -p "$HERMES_HOME"
touch "$HERMES_ENV"; chmod 600 "$HERMES_ENV"
if grep -q '^INSPECTIV_API_TOKEN=' "$HERMES_ENV" 2>/dev/null; then
  echo "• token already present in ~/.hermes/.env (left untouched)"
else
  printf '\n# Inspectiv researcher API token (api.bounty.inspectiv.com)\nINSPECTIV_API_TOKEN=%s\n' "$TOKEN" >> "$HERMES_ENV"
  echo "• token written to ~/.hermes/.env"
fi

# ── 2. mcp_servers.inspectiv → config.yaml ───────────────────────────────────
# Hermes resolves ${VAR} in mcp_servers env: from ~/.hermes/.env at connect time,
# and passes ONLY the explicit env mapping + a safe baseline to stdio children.
CONFIG_BLOCK="  inspectiv:
    command: \"$UV_BIN\"
    args:
      - run
      - --no-project
      - --with
      - mcp<2
      - --with
      - httpx
      - --with
      - pydantic
      - python
      - $SERVER_PY
    env:
      INSPECTIV_API_TOKEN: \"\${INSPECTIV_API_TOKEN}\"
    idle_timeout_seconds: 900
    timeout: 60"

mkdir -p "$HERMES_HOME"
if [ ! -f "$HERMES_CONFIG" ]; then
  printf 'mcp_servers:\n%s\n' "$CONFIG_BLOCK" > "$HERMES_CONFIG"
  echo "• created ~/.hermes/config.yaml with the inspectiv server"
elif grep -qE '^  inspectiv:' "$HERMES_CONFIG"; then
  echo "• mcp_servers.inspectiv already in config.yaml (left untouched)"
else
  if grep -qE '^mcp_servers:[[:space:]]*$' "$HERMES_CONFIG"; then
    # Insert right after the mcp_servers: line — valid regardless of position.
    # (BSD awk can't take multiline -v strings, so use sed ranges via a block file.)
    tmp="$HERMES_CONFIG.tmp-inspectiv"
    blockfile="$HERMES_CONFIG.block-inspectiv"
    printf '%s\n' "$CONFIG_BLOCK" > "$blockfile"
    {
      sed -n '1,/^mcp_servers:[ \t]*$/p' "$HERMES_CONFIG"
      cat "$blockfile"
      sed -n '/^mcp_servers:[ \t]*$/,$p' "$HERMES_CONFIG" | tail -n +2
    } > "$tmp"
    rm -f "$blockfile"
    [ -s "$tmp" ] && mv "$tmp" "$HERMES_CONFIG"
    echo "• inspectiv server inserted into mcp_servers (config.yaml)"
  elif grep -qE '^mcp_servers:[[:space:]]*\S' "$HERMES_CONFIG"; then
    die "config.yaml has an inline 'mcp_servers:' mapping — add the inspectiv entry by hand"
  else
    printf '\nmcp_servers:\n%s\n' "$CONFIG_BLOCK" >> "$HERMES_CONFIG"
    echo "• mcp_servers section appended to config.yaml"
  fi
fi

# ── 3. Skill → ~/.hermes/skills ──────────────────────────────────────────────
mkdir -p "$HERMES_SKILLS"
rm -rf "$HERMES_SKILLS/inspectiv-bugbounty"
cp -R "$SKILL_SRC" "$HERMES_SKILLS/inspectiv-bugbounty"
echo "• skill installed: ~/.hermes/skills/inspectiv-bugbounty"

# ── 4. Verify ────────────────────────────────────────────────────────────────
echo
echo "Done. Restart Hermes (or run /reload-mcp in a session) — tools appear as mcp_inspectiv_*"
if command -v hermes >/dev/null 2>&1; then
  echo "Verifying connection (hermes mcp test inspectiv)…"
  hermes mcp test inspectiv || echo "note: if this failed, run 'hermes mcp test inspectiv' after /reload-mcp or a restart"
fi
