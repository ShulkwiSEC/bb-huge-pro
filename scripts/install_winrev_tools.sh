#!/usr/bin/env bash
# Idempotent installer for the Windows PE static+dynamic analysis stack.
# Safe to re-run: every step checks the current state before acting and
# skips anything already present. See memory/tools/ and
# memory/playbooks/windows-pe-analysis.md for what each tool is for.
set -uo pipefail

SUDO=""
if [ "$(id -u)" -ne 0 ]; then
    SUDO="sudo"
fi

# winetricks isn't installed via apt - confirmed absent from Kali's current
# repo index entirely (`apt-cache search winetricks` returns nothing on
# both this box and a fresh kali-rolling container, not a mirror artifact).
# It's a single upstream POSIX script; installed separately below.
APT_PKGS=(wine wine64 wine32:i386 qemu-user ghidra rizin rizin-cutter detect-it-easy)
PIP_PKGS=(lief flare-capa flare-floss ropper qiling)

FAILED=()

echo "== apt packages =="
# Self-heal: a prior interrupted dpkg operation blocks every subsequent
# install with "dpkg was interrupted" (seen for winetricks/rizin/
# rizin-cutter/detect-it-easy in one real run). No-op if dpkg is clean.
$SUDO dpkg --configure -a
# wine32:i386 needs multiarch enabled first, or apt can't see the package
# at all - confirmed live: running any PE32 (32-bit) target under a
# wine64-only install refuses to run and names this exact fix. No-op if
# i386 is already an enabled foreign architecture.
$SUDO dpkg --add-architecture i386
$SUDO apt-get update -qq
for pkg in "${APT_PKGS[@]}"; do
    if dpkg -s "$pkg" >/dev/null 2>&1; then
        echo "skip  $pkg (already installed)"
        continue
    fi
    echo "install $pkg"
    ok=""
    # Retry: a specific Kali mirror (mirror1.sox.rs, seen twice - once
    # installing this box's own prerequisites, once in a clean-room
    # container test) is unreachable from this network but still gets
    # round-robined into fetch attempts, aborting the whole apt
    # transaction on one unlucky package. A retry re-resolves mirrors and
    # reliably routes around it - confirmed working both times.
    for attempt in 1 2 3; do
        if $SUDO apt-get install -y "$pkg"; then
            ok=1
            break
        fi
        echo "  retry $pkg ($attempt/3) after a possible flaky-mirror fetch failure"
    done
    [ -n "$ok" ] || FAILED+=("apt:$pkg")
done

echo
echo "== winetricks (upstream script, not apt - see note above) =="
WINETRICKS_BIN="$HOME/.local/bin/winetricks"
if [ -x "$WINETRICKS_BIN" ]; then
    echo "skip  winetricks (already installed)"
else
    echo "install winetricks"
    mkdir -p "$HOME/.local/bin"
    if curl -fsSL -o "$WINETRICKS_BIN" \
        https://raw.githubusercontent.com/Winetricks/winetricks/master/src/winetricks; then
        chmod +x "$WINETRICKS_BIN"
    else
        FAILED+=("winetricks")
    fi
fi

echo
echo "== pip packages (--user) =="
for pkg in "${PIP_PKGS[@]}"; do
    if pip3 show "$pkg" >/dev/null 2>&1; then
        echo "skip  $pkg (already installed)"
        continue
    fi
    echo "install $pkg"
    if ! pip3 install --user --break-system-packages "$pkg"; then
        FAILED+=("pip:$pkg")
    fi
done

echo
echo "== capa rules + signatures (capa is non-functional without both) =="
# Confirmed live against a real compiled PE: `capa target.exe` with no -r/-s
# fails outright - "ERROR capa: default embedded rules not found!" - despite
# --help claiming "use embedded rules by default". The PyPI wheel ships code
# only; rules and FLIRT signatures are separate upstream repos.
CAPA_RULES="$HOME/.local/share/capa-rules"
if [ -d "$CAPA_RULES/.git" ]; then
    echo "skip  capa-rules (already cloned)"
elif ! git clone --depth 1 https://github.com/mandiant/capa-rules.git "$CAPA_RULES"; then
    FAILED+=("capa-rules")
fi
CAPA_SIGS="$HOME/.local/share/capa-sigs"
if [ -d "$CAPA_SIGS" ] && [ -n "$(ls -A "$CAPA_SIGS" 2>/dev/null)" ]; then
    echo "skip  capa-sigs (already fetched)"
else
    mkdir -p "$CAPA_SIGS"
    tmp_capa_src="$(mktemp -d)"
    if git clone --depth 1 --filter=blob:none --sparse https://github.com/mandiant/capa.git "$tmp_capa_src" \
        && (cd "$tmp_capa_src" && git sparse-checkout set sigs) \
        && cp -r "$tmp_capa_src"/sigs/* "$CAPA_SIGS"/; then
        :
    else
        FAILED+=("capa-sigs")
    fi
    rm -rf "$tmp_capa_src"
fi

echo
echo "== pipx (isolated env for speakeasy-emulator) =="
# speakeasy-emulator hard-pins unicorn==1.0.2 and actually needs that exact
# major version (unicorn 2.x removed the internal attribute it imports:
# `unicorn.unicorn._uc` - confirmed by testing, not just an overcautious
# pin). That conflicts directly with qiling/pwntools, which both need
# unicorn>=2.0.1 in the same environment - the two cannot share a
# site-packages, so speakeasy gets its own pipx venv instead of --user pip.
if ! command -v pipx >/dev/null 2>&1; then
    echo "pipx not found, cannot isolate speakeasy-emulator"
    FAILED+=("pipx:speakeasy-emulator")
elif pipx list --short 2>/dev/null | grep -q '^speakeasy-emulator '; then
    echo "skip  speakeasy-emulator (already installed via pipx)"
else
    echo "install speakeasy-emulator (pipx)"
    # setuptools<81: unicorn 1.0.2 imports distutils/pkg_resources, both
    # gone from modern Python/setuptools (confirmed failing on Python 3.13
    # with setuptools 84) - pin restores the compat shims it needs.
    if ! pipx install speakeasy-emulator \
        || ! pipx inject speakeasy-emulator "setuptools<81"; then
        FAILED+=("pipx:speakeasy-emulator")
    fi
fi

echo
echo "== dotnet tool =="
if dotnet tool list -g 2>/dev/null | grep -qi ilspycmd; then
    echo "skip  ilspycmd (already installed)"
elif ! command -v dotnet >/dev/null 2>&1; then
    echo "dotnet SDK not found, cannot install ilspycmd"
    FAILED+=("dotnet:ilspycmd")
else
    echo "install ilspycmd"
    # TERM=dumb: dotnet's terminfo parser throws "The terminfo database is
    # invalid" on modern ncurses-generated entries (e.g. xterm-256color) -
    # confirmed on this box, dumb avoids it entirely.
    # --version 8.2.0.7535: the newest ilspycmd still targeting net6.0 -
    # this box's installed SDK; later releases require net10.0 and fail to
    # restore. Bump this pin if the dotnet SDK here is ever upgraded.
    if ! TERM=dumb dotnet tool install -g ilspycmd --version 8.2.0.7535; then
        FAILED+=("dotnet:ilspycmd")
    fi
fi

echo
echo "== verification =="
check() { command -v "$1" >/dev/null 2>&1 && echo "OK   $1" || echo "MISS $1"; }
check wine
# wine64 the apt package doesn't ship a `wine64` binary (only wine/
# wine-stable). Give agents the conventional command they probe for.
if ! command -v wine64 >/dev/null 2>&1 && [ -x /usr/lib/wine/wine64 ]; then
    ln -sfn /usr/lib/wine/wine64 "$HOME/.local/bin/wine64"
fi
check wine64
dpkg -s wine32:i386 >/dev/null 2>&1 && echo "OK   wine32:i386" || echo "MISS wine32:i386"
check qemu-x86_64
check winetricks
check winedbg
check ghidra
[ -x /usr/share/ghidra/support/analyzeHeadless ] && echo "OK   analyzeHeadless" || echo "MISS analyzeHeadless"
check rizin
check cutter
check diec
check ropper
python3 -c "import lief" 2>/dev/null && echo "OK   python:lief" || echo "MISS python:lief"
# capa/floss install as real console scripts (`capa`, `floss`), not
# `python3 -m capa`/`python3 -m floss` - check the command, matching how
# they're actually invoked.
check capa
[ -d "$HOME/.local/share/capa-rules/.git" ] && echo "OK   capa-rules" || echo "MISS capa-rules"
[ -n "$(ls -A "$HOME/.local/share/capa-sigs" 2>/dev/null)" ] && echo "OK   capa-sigs" || echo "MISS capa-sigs"
check floss
python3 -c "import qiling" 2>/dev/null && echo "OK   python:qiling" || echo "MISS python:qiling"
check speakeasy
[ -x "$HOME/.dotnet/tools/ilspycmd" ] || command -v ilspycmd >/dev/null 2>&1 && echo "OK   ilspycmd" || echo "MISS ilspycmd"

if [ "${#FAILED[@]}" -gt 0 ]; then
    echo
    echo "Failed steps: ${FAILED[*]}"
    exit 1
fi
