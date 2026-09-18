---
name: project-recon-pipeline-modular-split
description: Recon engine (app/recon_pipeline/) shipped as a modular package split across discovery/liveness/historical/js_miner/misconfig/checkpoint/sync/graph — full spec at tmp/recon-engine-specs/ and documentations/system/20-recon-engine.md
metadata:
  type: project
---

Completed 2026-09-18: a prior Codex session built a logic-complete 995-line
`app/recon_pipeline/engine.py` (five-stage deterministic recon pipeline,
atomic checkpoint/resume machinery) against `tmp/recon-engine-specs/00-04`. The
operator explicitly rejected the monolithic-file layout and asked for a full
modular split, which is now done:

- `checkpoint/state.py` + `checkpoint/executor.py` — schema, locks, atomic
  manifest, drift detection, and the resume/execute engine. Nothing else
  imports from `checkpoint.executor` except the top package `__init__.py`
  (avoids a discovery/liveness/etc <-> checkpoint import cycle: stage packages
  only ever import from `checkpoint.state`, never `checkpoint.executor`, since
  `executor.py` is what imports the stage packages).
- `discovery/`, `liveness/`, `historical/`, `js_miner/`, `misconfig/` — one
  stage each, exposing exactly `build_input(state, run_dir, snapshot_guard)`
  and `execute(state_path, unit, items)`. `checkpoint/executor.py`'s
  `SystemExecutor` dispatches to these via small registries
  (`STAGE_BUILDERS`/`STAGE_EXECUTE`/`STAGE_TOOLS`) — it has zero per-tool logic
  itself.
- `sync/` (folded from a flat `sync.py`) — bidirectional workspace<->portal
  bridge, now also writes the Graphify run-summary note on a terminal push and
  returns `vault_rebuild_needed`.
- `graph/` — new: deterministic (zero-AI) Graphify/Obsidian run-summary note
  writer, `memory/programs/<slug>/recon/<run_id>-summary.md`.

**Why this reads as "not a rewrite":** function bodies were relocated verbatim
where possible; only the per-stage `if/elif` dispatch in the old
`_stage_input`/`SystemExecutor` became per-package functions. All prior tests
plus two new coverage gaps I found (blocked_scope, blocked_drift — see
`tests/test_recon_pipeline.py`) pass unchanged in behavior.

See [[reference_graphify_ignores_gitignored_memory]] for a gap found while
building the `graph/` package's required self-check.
