#!/usr/bin/env python3
"""Ingest an external Markdown knowledge base into the memory vault.

One command turns any git repo of Markdown notes (AllAboutBugBounty,
PayloadsAllTheThings, HackTricks, ...) into a first-class, graphify-queryable
corpus under `memory/kb/<slug>/`: original content is preserved verbatim under a
provenance frontmatter block, a hub `INDEX.md` wikilinks every note so the graph
stays connected, and `memory/kb/manifest.json` records url/commit/license so the
corpus is reproducible and refreshable. Re-running pulls the latest and
regenerates idempotently.

    python3 scripts/ingest_corpus.py <git-url> [--name slug] [--ref branch]
    python3 scripts/ingest_corpus.py --demo        # network-free self-check

The memory index (MEMORY.md) shards on this: it lists one line per corpus (the
hub INDEX), never every file, so the vault scales to many large corpora without
bloating the top-level index.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB_ROOT = ROOT / "memory" / "kb"
MANIFEST = KB_ROOT / "manifest.json"
TEXT_EXTS = {".md", ".markdown", ".txt"}
MAX_FILE_BYTES = 512 * 1024  # skip bulk wordlists/dumps — the vault holds knowledge notes, not payload data
FRONTMATTER_RE = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "kb"


def today() -> str:
    return _dt.date.today().isoformat()


def infer_vuln_class(rel_path: Path) -> str:
    """Vuln-class / topic tag. For dir-per-vuln layouts (PayloadsAllTheThings,
    HowToHunt: 'XSS Injection/README.md', 'XSS Injection/CSP Bypass.md') the
    top-level directory is the class; for flat files (AllAboutBugBounty:
    'SQL Injection.md') the filename stem is."""
    parts = rel_path.parts
    if len(parts) > 1:
        return slugify(parts[0])
    return slugify(rel_path.stem)


def title_of(path: Path, body: str) -> str:
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem.replace("-", " ").replace("_", " ").strip()


def strip_frontmatter(body: str) -> str:
    """Drop an existing frontmatter block so re-ingest doesn't nest them."""
    return FRONTMATTER_RE.sub("", body, count=1)


def make_frontmatter(meta: dict) -> str:
    lines = ["---"]
    for key in ("source", "source_url", "source_path", "license", "ingested_at", "vuln_class", "node_type"):
        val = meta.get(key, "")
        lines.append(f"{key}: {val}")
    lines.append("---\n")
    return "\n".join(lines)


def detect_license(src_dir: Path) -> str:
    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING"):
        p = src_dir / name
        if p.is_file():
            first = next((ln.strip() for ln in p.read_text(errors="replace").splitlines() if ln.strip()), "")
            return first[:80] or name
    return "unknown (see source repo)"


def wikilink(rel_from_memory: Path, title: str) -> str:
    # Mirror build_memory_index.link_for: markdown notes resolve without suffix.
    target = str(rel_from_memory.with_suffix("")) if rel_from_memory.suffix in TEXT_EXTS else str(rel_from_memory)
    return f"- [[{target}|{title}]]"


def ingest_from_dir(src_dir: Path, slug: str, source_url: str, commit: str,
                    ref: str = "", license_name: str = "") -> dict:
    """Network-free core: normalize every text note from src_dir into
    memory/kb/<slug>/, write the hub INDEX, update the manifest. Returns the
    manifest entry. Testable without cloning."""
    src_dir = Path(src_dir)
    kb_dir = KB_ROOT / slug
    if kb_dir.exists():
        shutil.rmtree(kb_dir)          # clean regenerate — idempotent re-ingest
    kb_dir.mkdir(parents=True, exist_ok=True)

    license_name = license_name or detect_license(src_dir)
    ingested_at = today()
    entries: list[tuple[Path, str]] = []   # (rel path under memory/, title)

    for src in sorted(src_dir.rglob("*")):
        if not src.is_file() or src.suffix.lower() not in TEXT_EXTS:
            continue
        if ".git" in src.parts:
            continue
        if src.stat().st_size > MAX_FILE_BYTES:   # bulk wordlist/dump, not a knowledge note
            continue
        rel = src.relative_to(src_dir)
        body = strip_frontmatter(src.read_text(errors="replace"))
        meta = {
            "source": slug,
            "source_url": source_url,
            "source_path": str(rel),
            "license": license_name,
            "ingested_at": ingested_at,
            "vuln_class": infer_vuln_class(rel),
            "node_type": "kb",
        }
        dest = kb_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(make_frontmatter(meta) + "\n" + body.lstrip("\n"))
        entries.append((dest.relative_to(KB_ROOT.parent), title_of(src, body)))

    # Preserve upstream license file for attribution.
    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING"):
        lic = src_dir / name
        if lic.is_file():
            shutil.copy2(lic, kb_dir / "LICENSE")
            break

    _write_hub_index(kb_dir, slug, source_url, commit, ref, license_name, ingested_at, entries)
    entry = {
        "name": slug,
        "url": source_url,
        "ref": ref,
        "commit": commit,
        "license": license_name,
        "file_count": len(entries),
        "ingested_at": ingested_at,
    }
    _update_manifest(slug, entry)
    return entry


def _write_hub_index(kb_dir: Path, slug: str, url: str, commit: str, ref: str,
                     license_name: str, ingested_at: str, entries) -> None:
    """A connected hub note: wikilinks every corpus note so graphify keeps full
    connectivity, grouped by top-level folder for readability."""
    groups: dict[str, list] = {}
    for rel, title in entries:
        parts = rel.relative_to(Path("kb") / slug).parts
        group = parts[0] if len(parts) > 1 else "(root)"
        groups.setdefault(group, []).append((rel, title))

    out = [
        f"# {slug} (knowledge base)",
        "",
        f"Source: {url}" + (f" @ `{commit[:12]}`" if commit else ""),
        f"License: {license_name}. Ingested {ingested_at}. {len(entries)} notes.",
        "",
        "Ingested via `scripts/ingest_corpus.py`; content preserved verbatim under a"
        " provenance frontmatter block. Original attribution/license retained.",
    ]
    for group in sorted(groups):
        out += ["", f"## {group}", ""]
        out += [wikilink(rel, title) for rel, title in sorted(groups[group])]
    (kb_dir / "INDEX.md").write_text("\n".join(out) + "\n")


def _update_manifest(slug: str, entry: dict) -> None:
    KB_ROOT.mkdir(parents=True, exist_ok=True)
    data = {}
    if MANIFEST.is_file():
        try:
            data = json.loads(MANIFEST.read_text())
        except json.JSONDecodeError:
            data = {}
    data[slug] = entry
    MANIFEST.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def _git(args: list[str], cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def ingest(url: str, name: str = "", ref: str = "", rebuild: bool = True) -> dict:
    slug = slugify(name) if name else slugify(url.rstrip("/").split("/")[-1].removesuffix(".git"))
    with tempfile.TemporaryDirectory() as tmp:
        clone = Path(tmp) / slug
        clone_args = ["clone", "--depth", "1"]
        if ref:
            clone_args += ["--branch", ref]
        clone_args += [url, str(clone)]
        try:
            subprocess.run(["git", *clone_args], check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as exc:
            sys.stderr.write(f"clone failed: {exc.stderr or exc}\n")
            raise SystemExit(2)
        commit = _git(["rev-parse", "HEAD"], clone)
        entry = ingest_from_dir(clone, slug, url, commit, ref=ref)

    print(f"Ingested '{slug}': {entry['file_count']} notes -> memory/kb/{slug}/ "
          f"(commit {commit[:12]}, license: {entry['license']})")
    if rebuild:
        subprocess.run([sys.executable, str(ROOT / "scripts" / "build_memory_index.py")], check=False)
    return entry


def _demo() -> None:
    """Network-free self-check: ingest a synthetic 2-note corpus into a temp
    KB_ROOT and assert the core invariants."""
    global KB_ROOT, MANIFEST
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        src = tmp / "src"
        (src / "Bypass").mkdir(parents=True)
        (src / "SQL Injection.md").write_text("# SQL Injection\n\npayloads here\n")
        (src / "Bypass" / "WAF.md").write_text("---\nold: fm\n---\n# WAF Bypass\n\ntricks\n")
        (src / "LICENSE").write_text("MIT License\n\nCopyright ...\n")

        KB_ROOT = tmp / "kb"
        MANIFEST = KB_ROOT / "manifest.json"
        entry = ingest_from_dir(src, "demo", "https://example/demo", "deadbeef" * 5)

        sqli = (KB_ROOT / "demo" / "SQL Injection.md").read_text()
        assert entry["file_count"] == 2, entry
        assert sqli.startswith("---\nsource: demo\n"), "frontmatter missing"
        assert "vuln_class: sql-injection" in sqli, "vuln-class not inferred"
        assert "payloads here" in sqli, "original body lost"
        waf = (KB_ROOT / "demo" / "Bypass" / "WAF.md").read_text()
        assert waf.count("---\n") == 2, "existing frontmatter not stripped (nested)"
        idx = (KB_ROOT / "demo" / "INDEX.md").read_text()
        assert "[[kb/demo/SQL Injection|SQL Injection]]" in idx, "hub wikilink missing"
        assert (KB_ROOT / "demo" / "LICENSE").is_file(), "license not preserved"
        man = json.loads(MANIFEST.read_text())
        assert man["demo"]["commit"].startswith("deadbeef"), man
    print("ingest_corpus self-check OK")


def main() -> None:
    ap = argparse.ArgumentParser(description="Ingest an external Markdown knowledge base into memory/kb/.")
    ap.add_argument("url", nargs="?", help="git URL of the knowledge-base repo")
    ap.add_argument("--name", default="", help="corpus slug (default: repo name)")
    ap.add_argument("--ref", default="", help="branch or tag to clone (default: repo default)")
    ap.add_argument("--no-rebuild", action="store_true", help="skip the MEMORY.md/graph rebuild")
    ap.add_argument("--demo", action="store_true", help="run the network-free self-check and exit")
    args = ap.parse_args()

    if args.demo:
        _demo()
        return
    if not args.url:
        ap.error("url is required (or use --demo)")
    ingest(args.url, name=args.name, ref=args.ref, rebuild=not args.no_rebuild)


if __name__ == "__main__":
    main()
