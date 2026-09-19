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

**2026-09-19 follow-up (Smart Tips / recommended-next-actions engine):** a
prior agent session was killed mid-task leaving `app/recon_tips.py` +
`tests/test_recon_tips.py` uncommitted plus a matching diff to
`api.py`/`sync/__init__.py`/`mcp_server.py`/`tests/test_api.py`/this doc. On
inspection the leftover work was correct and complete, not half-built: field
names (`path`/`bundle_url` in `js_miner/endpoints.jsonl`,
`identifier`/`path`/`protocol` in `historical/urls.jsonl`, `template-id`/`host`
in `misconfigs/cloud_assets.jsonl`) all traced cleanly to the real per-stage
`execute()` output schemas (`js_miner/__init__.py`, `historical/__init__.py`
via `app.recon_runner._parse_url`, raw `nuclei -jsonl` passthrough in
`misconfig/__init__.py`) — kept verbatim. Verified live against the real
`bmc` program (id 19, `prohibited_testing_methods` includes
`automated_scanners`): `GET /programs/19/brief` returned a real
`ssrf_open_redirect` tip derived from its actual `historical/urls.jsonl` data,
correctly reworded to the manual-equivalent phrasing with no automated tool
named. Commit: see CHANGELOG 2026-09-19.

Gotcha for next time a mirror-file consumer is written: `write_agent_mirror()`
merges each stage's raw `run_dir/OUTPUT_FILES[stage]` rows straight into the
`programs/<slug>/recon/**/*.jsonl` mirror — it does **not** go through
`_map_rows()` (that transform only runs in `push_pipeline()`, for the
portal-entity import path). Read the stage's `execute()` for the real mirror
row schema, not `_map_rows()`.

**2026-09-19 fix (double-click "Start Pipeline" race → 500):** `create_run`
(checkpoint/state.py) is genuinely idempotent per `(program_id, target)` while
status is in `ACTIVE_RUN_STATES` — it holds a file lock and returns the
existing on-disk `run_id`, so two concurrent requests really do compute the
*same* `run_id`, not two different ones. But `background.py::prepare_pipeline_jobs`
queried `ReconJob.filter_by(run_id=...).first()` and only committed once at the
end of its loop over all scope targets — two concurrent Flask requests can both
see `job is None` before either commits, and the second's INSERT hits sqlite's
`UNIQUE` constraint on `recon_jobs.run_id` unhandled (500). Fix: commit the
`ReconJob` insert immediately (per run, not batched), and on `IntegrityError`
roll back and re-query — the other request's now-committed row is what gets
attached. `start_pipeline`/`start_recon_pipeline` needed zero changes since both
already treat `prepared` generically. Regression test forces the exact race
deterministically by making `db.session.add` insert a conflicting row via a raw
second sqlite3 connection right before the real add/commit:
`tests/test_recon_sync.py::ReconPipelineJobRaceTest`.

**2026-09-19 fix (trufflehog3 crash discards a whole `js_secret_mining` unit):**
`js_miner/__init__.py::execute()`'s `for item in items:` loop called
`_run_command(...)` (the `trufflehog3` subprocess) unguarded per item; a
non-zero exit raises `UnitFailure` from `checkpoint/state.py`, which propagated
straight out of `execute()`. `checkpoint/executor.py`'s `execute_run` loop
catches `UnitFailure` at the *unit* level (`_fail_unit`) — it never calls
`_commit_unit`, so the whole unit's `rows` list (every regex-based
`ENDPOINT_RE`/`SECRET_PATTERNS` finding for every OTHER item in the same
chunk) was discarded, and the unit was marked `failed` (non-retryable, since
the message has no rate-limit signal). Concretely: `trufflehog3` (the Python
secrets scanner, not the Go tool — it shells out via PyYAML) misparses a
leading `!function(...)` jQuery-IIFE — extremely common minified-JS shape — as
a YAML tag directive and throws unhandled. Fix: wrap just the
`_run_command(...)` call + its `for line in ...:` parse loop in
`try/except UnitFailure`, `warnings.append(f"trufflehog3 failed on
{bundle_url}: {failure}"[:300 chars])`, `continue` to the next item — matches
the existing "tool is not installed" warning pattern already in this function,
no new pattern invented. No other stage in `discovery/liveness/historical/misconfig`
had a comparable per-item external-tool wrapper to copy from (checked via
grep for `except UnitFailure` — none existed before this fix). Regression test
`tests/test_js_miner.py` calls `execute()` directly with `_run_command` mocked
to always raise `UnitFailure`, and `_http_text` returning bodies with a
distinct `api_key` per item; asserts both items' regex rows still return and no
exception propagates. Verified test fails (propagates) on the pre-fix code via
`git stash` before confirming the fix. `_fail_unit`/`execute_run` themselves
were correct and untouched — this was purely a missing containment boundary
inside one stage's `execute()`, not an executor bug.
