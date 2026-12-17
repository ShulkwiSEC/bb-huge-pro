#!/usr/bin/env bash
# One-command setup for new bb-huge collaborators.
# Usage: ./setup.sh
set -euo pipefail
cd "$(dirname "$0")"

echo "bb-huge setup"
echo "========================================"

echo
echo "== prerequisites =="
check() {
    if command -v "$1" >/dev/null 2>&1; then
        echo "OK   $1"
    else
        echo "MISS $1 ($2)"
    fi
}
check python3 "required"
check git "required"
check node "optional — needed to run the .opencode orchestration harness"
check npm "optional — needed to run the .opencode orchestration harness"
check uv "optional — speeds up Python dependency installs"

echo
echo "== python dependencies =="
if command -v uv >/dev/null 2>&1; then
    uv pip install -q -r requirements.txt
    PY=".venv/bin/python3"
else
    if [ ! -d .venv ]; then
        echo "creating .venv"
        python3 -m venv .venv
    fi
    .venv/bin/pip install -q -r requirements.txt
    PY=".venv/bin/python3"
fi

echo
echo "== .opencode orchestration harness deps (.opencode/) =="
if command -v npm >/dev/null 2>&1; then
    npm install --prefix .opencode --silent
else
    echo "skip: npm not found — install Node.js to use the .opencode orchestration harness"
fi

echo
echo "== opencode toolchain =="
if command -v opencode >/dev/null 2>&1; then
    echo "OK   opencode CLI ($(opencode --version 2>/dev/null | head -1))"
else
    echo "MISS opencode CLI — installing"
    set +e
    curl -fsSL https://opencode.ai/install | bash
    if ! command -v opencode >/dev/null 2>&1 && command -v npm >/dev/null 2>&1; then
        npm install -g opencode-ai@latest
    fi
    set -e
    if command -v opencode >/dev/null 2>&1; then
        echo "OK   opencode CLI (installed)"
    else
        echo "FAIL opencode CLI — install manually: https://opencode.ai/install"
    fi
fi

if [ -s .opencode/oh-my-opencode-slim.json ]; then
    echo "OK   oh-my-opencode-slim (already configured)"
elif command -v bunx >/dev/null 2>&1 || command -v npx >/dev/null 2>&1; then
    echo "MISS oh-my-opencode-slim — installing"
    set +e
    if command -v bunx >/dev/null 2>&1; then
        bunx oh-my-opencode-slim@latest install
    else
        npx -y oh-my-opencode-slim@latest install
    fi
    set -e
    if [ -s .opencode/oh-my-opencode-slim.json ]; then
        echo "OK   oh-my-opencode-slim (installed)"
    else
        echo "FAIL oh-my-opencode-slim — run manually: bunx oh-my-opencode-slim@latest install"
    fi
else
    echo "SKIP oh-my-opencode-slim (needs bun or npm)"
fi

if [ -f .cortexkit/magic-context.jsonc ] && grep -q '@cortexkit/opencode-magic-context' .opencode/opencode.json 2>/dev/null; then
    echo "OK   magic-context (configured in .opencode/opencode.json)"
else
    echo "MISS magic-context — add \"@cortexkit/opencode-magic-context@latest\" to .opencode/opencode.json's plugin list and a .cortexkit/magic-context.jsonc (docs: https://github.com/cortexkit/magic-context/blob/master/CONFIGURATION.md)"
fi

if grep -q '@prevalentware/opencode-goal-plugin' .opencode/opencode.json .opencode/tui.json 2>/dev/null; then
    echo "OK   opencode goal plugin (configured)"
else
    echo "MISS opencode goal plugin — add \"@prevalentware/opencode-goal-plugin\" to .opencode/opencode.json and .opencode/tui.json"
fi

echo
echo "== opencode final check =="
if command -v opencode >/dev/null 2>&1; then
    set +e
    opencode --version >/dev/null 2>&1 && echo "OK   opencode --version" || echo "FAIL opencode --version"
    opencode debug config >/dev/null 2>&1 && echo "OK   opencode debug config (config parses cleanly)" || echo "WARN opencode debug config (couldn't confirm automatically — check by hand: opencode debug config)"
    set -e
else
    echo "SKIP opencode final check (opencode CLI not installed)"
fi

echo
echo "== linking CLI into PATH =="
mkdir -p "$HOME/.local/bin"
ln -sf "$(pwd)/.opencode/skills/bb-huge/scripts/bb.py" "$HOME/.local/bin/bb-huge"
echo "linked bb-huge -> $HOME/.local/bin/bb-huge"
if [ -x .venv/bin/bbsa ]; then
    ln -sf "$(pwd)/.venv/bin/bbsa" "$HOME/.local/bin/bbsa"
    echo "linked bbsa -> $HOME/.local/bin/bbsa"
fi
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) echo "NOTE: $HOME/.local/bin is not on your PATH — add 'export PATH=\"\$HOME/.local/bin:\$PATH\"' to your shell rc." ;;
esac

# --- .env wizard -----------------------------------------------------------
# A plain-string filter+append instead of sed substitution, so values with
# regex/sed metacharacters (tokens, passwords) can't corrupt the file.
gen_hex32() { "$PY" -c "import secrets; print(secrets.token_hex(32))"; }
get_env_var() { [ -f .env ] && grep "^${1}=" .env 2>/dev/null | head -1 | cut -d= -f2- || true; }
set_env_var() {
    local key="$1" value="$2"
    if [ -f .env ]; then
        grep -v "^${key}=" .env > .env.tmp 2>/dev/null || true
        mv .env.tmp .env
    fi
    printf '%s=%s\n' "$key" "$value" >> .env
}

echo
if [ ! -f .env ]; then
    echo "Creating .env from .env.example"
    cp .env.example .env
fi

current_secret="$(get_env_var SECRET_KEY)"
if [ -z "$current_secret" ] || [[ "$current_secret" == *-change-me ]]; then
    set_env_var SECRET_KEY "$(gen_hex32)"
    echo "Generated a random SECRET_KEY"
fi

echo
echo "DEV_KEY is the password that authenticates the bb-huge CLI, MCP server, and API —"
echo "every agent and script on this machine will use it (sent as the X-Dev-Key header)."
current_dev_key="$(get_env_var DEV_KEY)"
has_real_dev_key=0
suffix=" [Enter to auto-generate]"
if [ -n "$current_dev_key" ] && [[ "$current_dev_key" != *-change-me ]]; then
    has_real_dev_key=1
    suffix=" [already set, Enter to keep]"
fi
read -r -s -p "Set DEV_KEY${suffix}: " dev_key
echo
if [ -n "$dev_key" ]; then
    set_env_var DEV_KEY "$dev_key"
elif [ "$has_real_dev_key" -eq 0 ]; then
    set_env_var DEV_KEY "$(gen_hex32)"
    echo "Generated a random DEV_KEY"
fi

# (label, "KEY|prompt|secret?;KEY2|prompt2|secret2?;...")
PLATFORM_LABELS=(
    "HackerOne"
    "Bugcrowd"
    "Intigriti"
    "Hackenproof"
    "YesWeHack"
    "Inspectiv"
    "BugBounty.sa"
    "Postimages (PoC media hosting)"
    "Imgur (fallback media host)"
    "YourImageShare (preferred media host)"
)
PLATFORM_FIELDS=(
    "H1_MCP_TOKEN|H1 MCP token (base64 of username:api_key)|1"
    "BUGCROWD_API_USERNAME|Bugcrowd API username|0;BUGCROWD_API_PASSWORD|Bugcrowd API password|1"
    "INTIGRITI_API_TOKEN|Intigriti researcher API token|1"
    "HACKENPROOF_API_KEY|Hackenproof API key|1"
    "YWH_PAT|YesWeHack personal access token (ywh_pat_...)|1"
    "INSPECTIV_API_TOKEN|Inspectiv researcher API token|1"
    "BUGBOUNTY_SA_TOKEN|BugBounty.sa API token|1"
    "POSTIMAGES_EMAIL|Postimages.cc account email|0;POSTIMAGES_PASSWORD|Postimages.cc account password|1;POSTIMAGES_GALLERY|Postimages.cc gallery name|0"
    "IMGUR_CLIENT_ID|Imgur anonymous Client-ID|0"
    "YOURIMAGESHARE_API_KEY|YourImageShare API key|1"
)

echo
echo "Platform API tokens (all optional — skip any you don't use yet)."
echo
for i in "${!PLATFORM_LABELS[@]}"; do
    printf "  [%d] %s\n" "$((i + 1))" "${PLATFORM_LABELS[$i]}"
done
echo
read -r -p "Select the platforms you have accounts for (e.g. 1 3 5, 'all', or Enter to skip): " selection
selected_indices=()
if [ "$selection" = "all" ]; then
    for i in "${!PLATFORM_LABELS[@]}"; do selected_indices+=("$i"); done
else
    for tok in $selection; do
        if [[ "$tok" =~ ^[0-9]+$ ]] && [ "$tok" -ge 1 ] && [ "$tok" -le "${#PLATFORM_LABELS[@]}" ]; then
            selected_indices+=("$((tok - 1))")
        fi
    done
fi
for idx in "${selected_indices[@]}"; do
    echo
    echo "-- ${PLATFORM_LABELS[$idx]} --"
    IFS=';' read -ra fields <<< "${PLATFORM_FIELDS[$idx]}"
    for field in "${fields[@]}"; do
        IFS='|' read -r key prompt_text secret <<< "$field"
        hint="$(grep -B1 "^${key}=" .env.example 2>/dev/null | grep '^#' | sed 's/^# \{0,1\}//')"
        [ -n "$hint" ] && echo "  $hint"
        existing="$(get_env_var "$key")"
        field_suffix=""
        [ -n "$existing" ] && field_suffix=" [already set, Enter to keep]"
        if [ "$secret" = "1" ]; then
            read -r -s -p "${prompt_text}${field_suffix}: " value
            echo
        else
            read -r -p "${prompt_text}${field_suffix}: " value
        fi
        [ -n "$value" ] && set_env_var "$key" "$value"
    done
done
echo
echo "Saved .env"

echo
echo "Platform MCP servers ship enabled by default — disable any you didn't configure"
echo "in .mcp.json / .opencode/opencode.json / .opencode/config.toml."

echo
echo "== self-diagnostic =="
set +e
"$PY" .opencode/skills/bb-huge/scripts/bb.py doctor
doctor_status=$?
set -e
if [ "$doctor_status" -ne 0 ]; then
    echo
    echo "Start the portal first: python run.py"
fi

echo
echo "Need the community platform MCP servers too? Run: ./scripts/setup_platform_mcps.sh"

cat <<'EOF'

== get started ==
OpenCode does a better job initializing a program than any CLI command or web form —
it can ask clarifying questions and write real scope/policy content instead of a blank
template. From the repo root:

  opencode

Then, in that session, type:

  /bb-huge init

  Create a new program named <NAME>. Platform: <PLATFORM>. Program URL: <URL>.
  Authorized in-scope assets: <SCOPE>. Out-of-scope rules: <EXCLUSIONS>.

Once it's created, start a fresh session in the generated workspace:

  cd programs/<workspace-slug>
  opencode

  /bb-huge

  Start an authorized bug bounty hunt for <NAME>. Read PROGRESS.md and
  scope.generated.yaml, query the program brief, and work the attack surface
  toward a confirmed finding (e.g. "gain RCE on the admin panel").
EOF

check_repo_exists() {
    if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
        gh api "repos/$1" >/dev/null 2>&1
    else
        command -v curl >/dev/null 2>&1 && curl -fsS -o /dev/null "https://api.github.com/repos/$1"
    fi
}
star_repo() {
    local repo="$1"
    check_repo_exists "$repo" || return 0
    if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
        if gh api -X PUT "user/starred/${repo}" >/dev/null 2>&1; then
            echo "Starred ${repo}"
        else
            echo "Could not star ${repo} automatically (already starred, or gh needs more scope) — https://github.com/${repo}"
        fi
    else
        echo "Star it: https://github.com/${repo}"
    fi
}

echo
echo "== knowledge stack (FalkorDB, always-on) =="
if [ "${BB_SETUP_KNOWLEDGE:-1}" = "1" ] && command -v docker >/dev/null 2>&1 && command -v socat >/dev/null 2>&1 && command -v systemctl >/dev/null 2>&1; then
    read -r -p "Install the always-on knowledge stack (FalkorDB + file watcher + git/opencode triggers)? [Y/n]: " kg_choice
    if [[ ! "$kg_choice" =~ ^[Nn] ]]; then
        ./scripts/install-knowledge-services || echo "Knowledge stack install failed; re-run ./scripts/install-knowledge-services later."
    fi
else
    echo "skipped (needs docker, socat and systemd; set BB_SETUP_KNOWLEDGE=0 to silence)"
fi

echo
read -r -p "Star bb-huge on GitHub to help others find it? [Y/n]: " star_choice
if [[ ! "$star_choice" =~ ^[Nn] ]]; then
    star_repo "ShulkwiSEC/bb-huge-pro"
    star_repo "ShulkwiSEC/bb-huge"
fi
