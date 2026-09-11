#!/usr/bin/env python3
"""Search and stage HackTricks pages as research input for memory curation.

This deliberately does not mirror HackTricks into ``memory/``. HackTricks is
CC BY-NC 4.0 and contains some third-party material. The curated memory vault
should contain compact, verified synthesis with citations, not a copied book.

Examples:
    python3 scripts/hacktricks_source.py sync
    python3 scripts/hacktricks_source.py search "jwt kid injection"
    python3 scripts/hacktricks_source.py show pentesting-web/hacking-jwt-json-web-tokens.md
    python3 scripts/hacktricks_source.py stage pentesting-web/hacking-jwt-json-web-tokens.md
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath


REPO_URL = "https://github.com/HackTricks-wiki/hacktricks.git"
WEB_ROOT = "https://github.com/HackTricks-wiki/hacktricks/blob"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE = PROJECT_ROOT / ".tmp" / "sources" / "hacktricks"
DEFAULT_STAGE = PROJECT_ROOT / ".tmp" / "research" / "hacktricks"
DEFAULT_CATALOG = DEFAULT_STAGE / "catalog.json"
TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_.+-]*", re.IGNORECASE)

CATEGORY_PREFIXES = {
    "AI/": "ai-ml",
    "binary-exploitation/": "pwn",
    "crypto/": "crypto",
    "reversing/": "reverse",
    "stego/": "forensics",
    "pentesting-web/": "web",
    "mobile-pentesting/": "reverse",
    "hardware-physical-access/": "hardware",
    "network-services-pentesting/": "network",
    "linux-hardening/": "misc",
    "windows-hardening/": "misc",
    "macos-hardening/": "misc",
}


@dataclass(frozen=True)
class Page:
    path: str
    title: str
    score: int
    url: str


def run_git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return result.stdout.strip()


def sync(cache: Path) -> str:
    cache = cache.resolve()
    if cache.exists() and not (cache / ".git").is_dir():
        raise SystemExit(f"refusing to replace non-git cache directory: {cache}")

    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "clone", "--depth", "1", "--filter=blob:none", REPO_URL, str(cache)],
            check=True,
        )
    else:
        remote = run_git(cache, "remote", "get-url", "origin")
        accepted = {REPO_URL, REPO_URL.removesuffix(".git")}
        if remote not in accepted:
            raise SystemExit(f"refusing to update cache with unexpected origin: {remote}")
        subprocess.run(["git", "-C", str(cache), "pull", "--ff-only"], check=True)

    return run_git(cache, "rev-parse", "HEAD")


def require_cache(cache: Path) -> str:
    if not (cache / ".git").is_dir():
        raise SystemExit("HackTricks cache is missing; run the sync command first")
    return run_git(cache, "rev-parse", "HEAD")


def markdown_paths(cache: Path) -> list[Path]:
    source = cache / "src"
    return sorted(p for p in source.rglob("*.md") if p.is_file())


def title_for(path: Path) -> str:
    for line in path.read_text(errors="replace").splitlines():
        if line.startswith("# "):
            return line[2:].strip().strip("# ")
    return path.stem.replace("-", " ").replace("_", " ").title()


def terms(value: str) -> set[str]:
    return {token.lower() for token in TOKEN_RE.findall(value) if len(token) > 1}


def page_url(commit: str, relative_path: str) -> str:
    return f"{WEB_ROOT}/{commit}/src/{relative_path}"


def category_for(relative_path: str) -> str:
    for prefix, category in CATEGORY_PREFIXES.items():
        if relative_path.startswith(prefix):
            return category
    lower = relative_path.lower()
    if "forensic" in lower or "pcap" in lower or "memory-dump" in lower:
        return "forensics"
    return "misc"


def write_catalog(cache: Path, output: Path, commit: str) -> int:
    source = cache / "src"
    pages = []
    for path in markdown_paths(cache):
        relative = path.relative_to(source).as_posix()
        pages.append(
            {
                "path": relative,
                "title": title_for(path),
                "category": category_for(relative),
                "source": page_url(commit, relative),
            }
        )
    payload = {
        "repository": REPO_URL,
        "commit": commit,
        "license": "CC BY-NC 4.0; individual third-party excerpts may have separate ownership",
        "pages": pages,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2) + "\n")
    return len(pages)


def rank_pages(cache: Path, query: str, commit: str, limit: int) -> list[Page]:
    wanted = terms(query)
    if not wanted:
        return []

    pages: list[Page] = []
    source = cache / "src"
    for path in markdown_paths(cache):
        relative = path.relative_to(source).as_posix()
        title = title_for(path)
        path_terms = terms(relative)
        title_terms = terms(title)
        text_terms = terms(path.read_text(errors="replace"))
        matched = wanted & text_terms
        minimum_coverage = max(1, math.ceil(len(wanted) / 2))
        if len(matched) < minimum_coverage:
            continue
        score = (
            20 * len(matched)
            + 8 * len(wanted & title_terms)
            + 4 * len(wanted & path_terms)
        )
        if wanted <= text_terms:
            score += 10
        if score:
            pages.append(Page(relative, title, score, page_url(commit, relative)))

    pages.sort(key=lambda page: (-page.score, page.path))
    return pages[:limit]


def resolve_page(cache: Path, user_path: str) -> tuple[Path, str]:
    relative = PurePosixPath(user_path.removeprefix("src/"))
    if relative.is_absolute() or ".." in relative.parts or relative.suffix != ".md":
        raise SystemExit("page must be a relative Markdown path below HackTricks src/")

    source = (cache / "src").resolve()
    path = (source / Path(*relative.parts)).resolve()
    if source not in path.parents or not path.is_file():
        raise SystemExit(f"HackTricks page does not exist: {relative}")
    return path, relative.as_posix()


def stage_page(cache: Path, stage_root: Path, user_path: str, commit: str) -> Path:
    source, relative = resolve_page(cache, user_path)
    target = (stage_root / relative).resolve()
    root = stage_root.resolve()
    if root not in target.parents:
        raise SystemExit("resolved staging path escaped its root")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    metadata = {
        "source": page_url(commit, relative),
        "repository": REPO_URL,
        "commit": commit,
        "license": "CC BY-NC 4.0; individual third-party excerpts may have separate ownership",
        "purpose": "temporary research input; distill and independently verify before adding to memory/",
    }
    target.with_suffix(target.suffix + ".source.json").write_text(json.dumps(metadata, indent=2) + "\n")
    return target


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("sync", help="clone or fast-forward the local source cache")

    catalog_parser = subparsers.add_parser("catalog", help="inventory and classify every source page")
    catalog_parser.add_argument("--output", type=Path, default=DEFAULT_CATALOG)

    search_parser = subparsers.add_parser("search", help="rank source pages matching a query")
    search_parser.add_argument("query")
    search_parser.add_argument("--limit", type=int, default=20)
    search_parser.add_argument("--json", action="store_true")

    show_parser = subparsers.add_parser("show", help="print one page with provenance")
    show_parser.add_argument("path")

    stage_parser = subparsers.add_parser("stage", help="copy one page into ignored research staging")
    stage_parser.add_argument("path")
    stage_parser.add_argument("--output", type=Path, default=DEFAULT_STAGE)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    cache = args.cache.resolve()

    if args.command == "sync":
        commit = sync(cache)
        count = len(markdown_paths(cache))
        print(f"HackTricks synced at {commit} ({count} Markdown pages)")
        return

    commit = require_cache(cache)
    if args.command == "catalog":
        count = write_catalog(cache, args.output, commit)
        print(f"Cataloged {count} pages in {args.output}")
    elif args.command == "search":
        if args.limit < 1:
            raise SystemExit("--limit must be positive")
        pages = rank_pages(cache, args.query, commit, args.limit)
        if args.json:
            print(json.dumps([asdict(page) for page in pages], indent=2))
        else:
            for page in pages:
                print(f"{page.score:>3}  {page.path}\n     {page.title}\n     {page.url}")
    elif args.command == "show":
        path, relative = resolve_page(cache, args.path)
        print(f"Source: {page_url(commit, relative)}\nCommit: {commit}\nLicense: CC BY-NC 4.0\n")
        sys.stdout.write(path.read_text(errors="replace"))
    elif args.command == "stage":
        target = stage_page(cache, args.output, args.path, commit)
        try:
            display = target.relative_to(PROJECT_ROOT)
        except ValueError:
            display = target
        print(f"Staged {display}")


if __name__ == "__main__":
    main()
