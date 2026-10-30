#!/usr/bin/env python3
"""Rebuild the graphify knowledge graph over memory/: a Leiden-clustered graph
of every note's concepts and [[wikilinks]], queryable with `graphify query`,
`explain`, `god-nodes`, and `path`, browsable as an Obsidian sub-vault at
memory/graphify-out/obsidian/ (opens inside the existing memory/ vault,
alongside the hand-authored notes it never touches), and viewable as a
self-contained force-directed graph.html (served by the web dashboard at
/settings/memory-graph — see src/oh_my_ctf/web/app.py).

Semantic extraction goes through graphify's `opencode-cli` backend — it shells
out to the already-authenticated `opencode` CLI, so no separate API key is
needed — and is incremental: a rerun only re-extracts notes that changed
since the last graph.json. Safe to run without graphify/opencode installed:
prints a warning and exits 0 rather than blocking the memory index rebuild.

graphify classifies every .md note as a "document", which routes it through
LLM semantic extraction instead of the local/deterministic AST-equivalent
markdown parser (that parser — which resolves [[wikilinks]] to edges with
100% precision — only ever runs on files classified as "code"). The LLM
prompt has no markdown-link awareness, so it infers a sparse set of thematic
edges from prose and drops the vault's actual authored link structure almost
entirely (measured: 1663 real [[wikilinks]] on disk vs. 254 semantic edges
in one full extraction). `_merge_wikilink_edges` below closes that gap by
resolving every real [[wikilink]] the same way graphify's own markdown
extractor would and merging it in as a high-confidence structural edge on
top of the LLM's thematic ones — so the graph keeps full connectivity to
match memory/'s actual cross-linked design, not just what an LLM noticed.

Usage: python3 scripts/build_graph_index.py
Called automatically at the end of build_memory_index.py; run standalone to
force a graph-only rebuild.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MEMORY_DIR = REPO_ROOT / "memory"
GRAPH_JSON = MEMORY_DIR / "graphify-out" / "graph.json"

# Mirrors graphify.extractors.markdown's own wikilink regex and link resolver
# (reimplemented, not imported, since graphify lives in its own uv-tool venv
# and isn't guaranteed to be import-able from this repo's interpreter).
_WIKILINK_RE = re.compile(r"(?<!\!)\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]")
_LINKABLE_EXTS = {".md", ".mdx", ".qmd", ".markdown", ".rst", ".txt"}


def _resolve_wikilink(raw: str, source_dir: Path, basenames: "dict[str, Path] | None" = None) -> "Path | None":
    target = raw.strip().split("#", 1)[0].split("?", 1)[0].strip()
    if not target or "://" in target or target.lower().startswith(("mailto:", "tel:", "//", "data:")):
        return None
    suffix = Path(target).suffix.lower()
    if suffix == "":
        target += ".md"
        suffix = ".md"
    if suffix not in _LINKABLE_EXTS:
        return None
    candidate = Path(target)
    if not candidate.is_absolute():
        candidate = source_dir / candidate
    resolved = Path(os.path.normpath(str(candidate)))
    # Obsidian resolves a bare [[name]] vault-wide by basename when no
    # directory-qualified path matches; mirror that so cross-directory
    # wikilinks between notes become graph edges too.
    if basenames is not None and not resolved.exists() and "/" not in target:
        hit = basenames.get(Path(target).name.lower())
        if hit:
            return hit
    return resolved


def _merge_wikilink_edges(graph_path: Path, memory_dir: Path) -> int:
    """Resolve every real [[wikilink]] in memory/ to a graph edge between the
    linking file's node and the linked file's node, and merge it into
    graph.json as a structural edge. Idempotent — skips edges already
    present. Returns the number of edges added."""
    if not graph_path.exists():
        return 0
    g = json.loads(graph_path.read_text(encoding="utf-8"))

    file_to_node: dict[str, str] = {}
    for n in g["nodes"]:
        sf = n.get("source_file")
        if sf and sf not in file_to_node:
            file_to_node[sf] = n["id"]

    existing = {(e["source"], e["target"]) for e in g["links"]}
    basenames: dict[str, Path] = {}
    for md in sorted(memory_dir.rglob("*.md")):
        if "graphify-out" in md.parts or ".obsidian" in md.parts:
            continue
        basenames.setdefault(md.name.lower(), md)
    added = 0
    for md in memory_dir.rglob("*.md"):
        if "graphify-out" in md.parts or ".obsidian" in md.parts:
            continue
        src_node = file_to_node.get(str(md.relative_to(memory_dir)))
        if not src_node:
            continue
        text = md.read_text(encoding="utf-8", errors="replace")
        for m in _WIKILINK_RE.finditer(text):
            resolved = _resolve_wikilink(m.group(1), md.parent, basenames)
            if resolved is None:
                continue
            try:
                tgt_node = file_to_node.get(str(resolved.relative_to(memory_dir)))
            except ValueError:
                continue
            if not tgt_node or tgt_node == src_node or (src_node, tgt_node) in existing:
                continue
            existing.add((src_node, tgt_node))
            g["links"].append({
                "source": src_node, "target": tgt_node,
                "relation": "wikilink", "confidence": "EXTRACTED",
                "source_file": str(md.relative_to(memory_dir)), "_origin": "structural",
            })
            added += 1

    if added:
        graph_path.write_text(json.dumps(g), encoding="utf-8")
    return added


def run(*args: str) -> bool:
    env = dict(os.environ)
    env.setdefault("GRAPHIFY_opencode_CLI_MODEL", "haiku")
    return subprocess.run(["graphify", *args], cwd=REPO_ROOT, env=env).returncode == 0


def main() -> None:
    if shutil.which("graphify") is None:
        print("[graph-index] graphify not installed (uv tool install graphifyy) — skipping", file=sys.stderr)
        return
    if shutil.which("opencode") is None:
        print("[graph-index] opencode CLI not on PATH — skipping (needed for semantic extraction)", file=sys.stderr)
        return

    if not run("extract", "memory", "--backend", "opencode-cli", "--no-viz") or not GRAPH_JSON.exists():
        print("[graph-index] graphify extract failed — graph index not updated", file=sys.stderr)
        return

    added = _merge_wikilink_edges(GRAPH_JSON, MEMORY_DIR)
    if added:
        print(f"[graph-index] merged {added} [[wikilink]] edge(s) into graph.json")

    run("cluster-only", "memory", "--no-label", "--no-viz")
    run("export", "wiki", "--graph", str(GRAPH_JSON))
    run("export", "obsidian", "--graph", str(GRAPH_JSON), "--dir", str(MEMORY_DIR / "graphify-out" / "obsidian"))
    run("export", "html", "--graph", str(GRAPH_JSON), "--node-limit", "5000")
    print("[graph-index] rebuilt memory/graphify-out/ (graph.json, wiki/, obsidian/, graph.html)")


if __name__ == "__main__":
    main()
