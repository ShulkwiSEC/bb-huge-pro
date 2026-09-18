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

**2026-09-18/19 follow-up (bb recon query fix):** the operator-reported "No
matching nodes found" bug was not the ingestion-path-hardcoding they
suspected; root cause was two levels deeper in the installed `graphify` tool
itself — see [[reference_graphify_json_extractor_skips_data_json]] (no
`.jsonl` extractor, `.json` extractor skips data-shaped rows) and
[[reference_graphify_out_symlink_hazard]] (a costly one: `graphify update`
against a program workspace root writes through a symlink into the ONE shared
repo-wide graph, not an isolated one — caught and recovered from a same-day
backup, then redesigned to index `recon/` instead). Fix: `write_agent_mirror`
also writes `programs/<slug>/recon/RECON_INDEX.generated.md` (one Markdown
heading per host/URL/bundle) and auto-reindexes `recon/graphify-out/graph.json`;
`bb recon query --program <id>` reads it. Full detail:
`documentations/system/20-recon-engine.md` "Graphify / Obsidian mapping".

**2026-09-18 follow-up (zero-touch auto-sync + agent mirror tree):** the
operator's two asks composed cleanly onto the existing shape without touching
the boundary. `execute_run` (checkpoint/executor.py) took one new optional
`on_progress(stage, event)` callback, called after `_commit_unit` and after
`_materialize` — still just an opaque callable, so `checkpoint/` still imports
nothing from `app.db`/Flask/`sync` (verified by grep, not just asserted).
`background.py::run_pipeline_job` (the one choke point both UI and API/CLI
funnel through via `_start_pipeline_thread`) builds the actual callback and is
the only place that needed to know about both `execute_run` and `sync`. Zero
new cursor/lock machinery was needed for either requirement: push's existing
per-kind `sync.push.<kind>` cursor is already atomic-per-batch, so firing it
on every commit for free-riding real-time DB sync required no new
concurrency reasoning; the new cumulative agent mirror
(`programs/<slug>/recon/{discovery,liveness,historical,js_miner,misconfigs}/*.jsonl`,
distinct from the unchanged per-run `recon/<run_id>/*.jsonl`) skipped a
cursor entirely — `write_agent_mirror` just reads the stage's already-`_materialize`d
run file, natural-key-merges into the existing cumulative file, and does one
full atomic rewrite (`_atomic_write`), which is trivially safe under
interruption because there's no partial-append state to leave behind. Lesson:
when a stage already computes a deduped, complete-so-far output on every
materialize, a downstream cumulative mirror rarely needs its own cursor — full
recompute-and-atomic-rewrite is simpler and just as correct at this data
scale. Full detail: `documentations/system/20-recon-engine.md` "Auto-sync
trigger" and "Agent-facing mirror tree" sections; tests in
`tests/test_recon_sync.py` (auto-sync, mirror dedup-across-resume,
kill-mid-callback-then-resume).
