---
name: reference-graphify-out-symlink-hazard
description: every programs/<slug>/graphify-out is a symlink back to the single shared root graphify-out/ (app/workspaces.py ensure_program_workspace) — running `graphify update` against a program workspace root overwrites the shared, all-programs graph, not an isolated per-program one.
metadata:
  type: reference
---

Discovered the hard way 2026-09-18/19 while wiring auto-indexing for
`bb recon query --program` (see
[[project_recon_pipeline_modular_split]]). `app/workspaces.py`
`ensure_program_workspace()` runs
`_ensure_symlink(workspace / "graphify-out", repo_root / "graphify-out",
directory=True)` on *every* program, every call — so `programs/<slug>/
graphify-out` is never a real directory, always a symlink to the one shared
`graphify-out/` at the repo root. This is deliberate and documented
(`.claude/rules/memory.md`: "Each program workspace symlinks `memory/` and
`graphify-out/` back to these root directories, so the commands... work
unchanged from either the repo root or a program") — but it means
`graphify update programs/<slug> [--force]` does NOT produce an isolated
per-program graph. It re-walks `programs/<slug>/**` and writes the result
through the symlink into the ONE shared `graphify-out/graph.json`, silently
replacing the full-repo, all-programs graph with a single-program view.

**What actually happened:** ran `graphify update programs/bmc --no-cluster
--force` to test a hypothesis, got a plausible-looking 21-node "www.bmc.nl"
query result, and only then noticed `programs/bmc/graphify-out` was a symlink
and the repo-root `graphify-out/graph.json` had shrunk from 2621 source files
to a bmc-only manifest. Recovered because graphify itself writes a same-day
timestamped backup before an overwriting `update --force`
(`graphify-out/<YYYY-MM-DD>/{graph.json,manifest.json,...}`) — restored
`graph.json`+`manifest.json` from that backup and re-verified against a known
repo-code query (`write_agent_mirror` → found in `app/recon_pipeline/sync/
__init__.py`) before continuing. Do NOT assume a graphify backup will always
be there to save a repeat of this mistake — the backup only fires once per
calendar day, so a second same-day overwrite (even without --force, if
content differs) would not be recoverable this way.

**Rule going forward:** any per-program/isolated graphify index MUST target a
subdirectory that has no `graphify-out` symlink of its own — e.g.
`programs/<slug>/recon/` (confirmed clean: no symlink at that level; `graphify
update programs/<slug>/recon` creates a genuine
`programs/<slug>/recon/graphify-out/`). Before trusting any `graphify update
<path>` against a path under `programs/` or a workspace, `ls -la <path>` (or
`find <path> -maxdepth 1 -iname graphify-out`) first to confirm there's no
inherited symlink at or above that exact directory.

See [[reference_graphify_json_extractor_skips_data_json]].
