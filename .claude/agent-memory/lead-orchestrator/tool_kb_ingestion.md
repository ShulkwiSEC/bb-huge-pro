---
name: tool_kb_ingestion
description: Ingest external Markdown knowledge bases into memory/kb/ with scripts/ingest_corpus.py
metadata: 
  node_type: memory
  type: reference
  originSessionId: 95334230-ec19-4060-9782-cc4a27733a7a
  modified: 2026-09-15T16:49:31.452Z
---

Scalable KB ingestion added 2026-09-15 (commit d1367cb). To add any external
Markdown knowledge-base repo to the memory vault:

`python3 scripts/ingest_corpus.py <git-url> [--name slug] [--ref branch]`

It vendors the repo under `memory/kb/<slug>/` (provenance frontmatter over verbatim
content), writes a wikilinked hub `INDEX.md`, records url/commit/license/count in
`memory/kb/manifest.json`, and rebuilds the index+graph. Idempotent (re-run to
refresh). Network-free self-check: `--demo`.

`build_memory_index.py` shards on the manifest — `MEMORY.md`'s "Knowledge Bases"
section is one line per corpus (the hub INDEX), never per file, so it scales.
Corpus content is graphify-queryable (`graphify query "<q>" --graph
memory/graphify-out/graph.json`). Read-path (rules/memory.md, SKILL.md) consults
`memory/kb/<source>` by vuln class. SessionStart hook `.claude/hooks/kb_surface.py`
surfaces available corpora.

Ingested so far: `allaboutbugbounty` (52 vuln-class notes). Big repos
(PayloadsAllTheThings, HackTricks) were NOT vendored — they bloat git; ask the
operator or use a submodule. Related: [[project_pattern_intelligence_removed]].
