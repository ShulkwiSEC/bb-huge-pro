---
name: reference-graphify-json-extractor-skips-data-json
description: graphify's .json extractor only walks config/manifest JSON (package.json-style or a dependencies/extends/$ref/$schema/compilerOptions key), and there is no .jsonl extractor at all — data-shaped JSON/JSONL never produces graph nodes; Markdown headings do.
metadata:
  type: reference
---

Confirmed 2026-09-18/19 while fixing `bb recon query` returning "No matching
nodes found" for real recon pipeline data
(`.claude/agent-memory/dev-lifecycle-architect/project_recon_pipeline_modular_split.md`).

- `~/.local/lib/python3.14/site-packages/graphify/detect.py` `CODE_EXTENSIONS`
  lists `.json` but never `.jsonl` — a `.jsonl` file is skipped at file-type
  detection, before any extractor runs.
- `~/.local/lib/python3.14/site-packages/graphify/extractors/json_config.py`
  `extract_json()` deliberately returns `{"nodes": [], "edges": [], "skipped":
  ...}` for any `.json` file whose root isn't an object, or whose root object
  doesn't match a recognized config/manifest filename (`package.json`,
  `tsconfig.json`, ...) or carry a `dependencies`/`devDependencies`/`extends`/
  `$ref`/`$schema`/`compilerOptions` top-level key. This is intentional
  (#1224): AST-walking arbitrary data JSON produced orphan key-nodes. An array
  of flat data rows (recon output, API dumps, fixtures) always hits this path
  and produces zero nodes — no directory layout or file naming fixes it.
- `extractors/markdown.py` `extract_markdown()` DOES produce a real node per
  `#`..`######` heading (`node_kind: "heading"`, label = heading text
  verbatim), plus `contains`/`references` edges. Verified empirically: a file
  with `### www.test-host.example` produces a node whose label is exactly
  `www.test-host.example`, and `graphify query "www.test-host.example"` finds
  it directly.

**Takeaway for any future feature that wants generated/pipeline data to be
`graphify query`-able:** never rely on emitting `.json`/`.jsonl` for this.
Generate a `*.generated.md` mirror with one heading per queryable
entity instead — this repo already has that convention
(`app/recon_pipeline/sync/_write_recon_index_md`, `write_run_summary` in
`app/recon_pipeline/graph`). Verify a new case cheaply before building on it:
write a throwaway `.md`/`.json` fixture, `graphify update <scratch-dir>
--no-cluster --force`, inspect `graphify-out/graph.json` nodes directly rather
than assuming behavior from source reading alone.

See [[reference_graphify_out_symlink_hazard]],
[[reference_graphify_ignores_gitignored_memory]].
