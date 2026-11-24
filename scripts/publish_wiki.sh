#!/usr/bin/env bash
# Publish documentations/wiki/*.md to the GitHub wiki of this repository.
#
# GitHub creates the wiki's git repository only after the first page exists, and there is no API for that. Do it once:
#   repository -> Wiki tab -> "Create the first page" -> save anything.
# After that, this script replaces the wiki content with the files in documentations/wiki/.
#
# Usage: scripts/publish_wiki.sh [owner/repo]     (default: the origin remote)
set -euo pipefail
cd "$(dirname "$0")/.."

slug="${1:-$(git remote get-url origin | sed -E 's#(git@github.com:|https://github.com/)##; s#\.git$##')}"
url="https://github.com/${slug}.wiki.git"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

if ! git clone --quiet "$url" "$work/wiki" 2>/dev/null; then
    echo "Cannot clone $url" >&2
    echo "Create the first wiki page in the browser first (Wiki tab -> Create the first page), then re-run." >&2
    exit 1
fi

find "$work/wiki" -maxdepth 1 -type f -name '*.md' -delete
cp documentations/wiki/*.md "$work/wiki/"
cd "$work/wiki"
git add -A
if git diff --cached --quiet; then
    echo "Wiki already up to date."
    exit 0
fi
git commit --quiet -m "Update wiki from documentations/wiki"
git push --quiet origin HEAD
echo "Published to https://github.com/${slug}/wiki"
