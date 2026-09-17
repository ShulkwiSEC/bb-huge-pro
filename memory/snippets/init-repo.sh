#!/usr/bin/env bash
set -euo pipefail

source_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
check=false
if [[ "${1:-}" == "--check" ]]; then
    check=true
    shift
fi
target_root="${1:-$source_root}"
directories=(. catalog catalog/_template catalog/_template/scripts catalog/_template/guides catalog/_template/playbooks)

if ! $check; then
    for directory in "${directories[@]}"; do
        mkdir -p "$target_root/$directory"
    done
    for relative in README.md catalog/README.md catalog/_template/README.md catalog/_template/scripts/README.md catalog/_template/guides/README.md catalog/_template/playbooks/README.md; do
        if [[ "$target_root" != "$source_root" && ! -e "$target_root/$relative" ]]; then
            cp "$source_root/$relative" "$target_root/$relative"
        fi
    done
fi

missing=()
for directory in "${directories[@]}"; do
    [[ -f "$target_root/$directory/README.md" ]] || missing+=("$directory/README.md")
done
while IFS= read -r directory; do
    [[ -f "$directory/README.md" ]] || missing+=("${directory#"$target_root/"}/README.md")
done < <(find "$target_root/catalog" -mindepth 1 -type d -print 2>/dev/null | sort)

if ((${#missing[@]})); then
    printf 'Missing required README.md: %s\n' "${missing[*]}" >&2
    exit 1
fi

printf 'Script repository ready: %s\n' "$target_root"
