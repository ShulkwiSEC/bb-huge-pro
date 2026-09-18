# Changelog

## 2026-09-18

- Program detail page UX: moved the recon pipeline's Start/Pause/Resume
  controls out of the Pipeline tab and into the global program header
  (`.prog-banner-actions` in `detail.html`), so the operator can act on a
  running/paused scan from any tab, not just Pipeline (state-aware, same
  `active_pipeline_state`/`scoped_targets` logic, disabled Start when no scoped
  targets). Split the former monolithic `_recon_pipeline.html` into a thin
  composer plus `_pipeline_grid.html` (execution map, progress, live log, run
  history, Force resync) and a new consolidated recon data browser:
  `_recon_nav.html` (one pill sub-nav across asset kinds, `Asset.endpoints`,
  and `ReconEntry` categories, grouped "Assets"/"Recon" to disambiguate
  identically-named categories like `subdomain`) backed by a reusable
  `_category_table.html` macro (`category_table(columns, entries, row_macro)`).
  Elevated the pipeline execution-map cards and added color-coded
  Done/Live/Pending/Skipped module status labels. No backend/API changes;
  `_assets.html`/`_recon.html` tabs are untouched.

- Recon pipeline: added zero-touch auto-sync and an agent-facing mirror tree.
  `checkpoint/executor.py::execute_run` gained an optional `on_progress(stage,
  event)` callback fired on every unit commit and stage materialize;
  `background.py::run_pipeline_job` wires it to call the existing
  `push_pipeline` (DB) and a new `write_agent_mirror` (workspace) on every
  firing, so `POST .../pipeline/<run_id>/sync` / `bb recon sync` become
  optional forced-resync tools instead of a required step. Added
  `programs/<slug>/recon/{discovery,liveness,historical,js_miner,misconfigs}/*.jsonl` —
  a persistent, cumulative, natural-key-deduped mirror across every run for a
  program (distinct from the existing per-run `recon/<run_id>/*.jsonl` files,
  which are unchanged), scaffolded eagerly at run creation
  (`ensure_agent_mirrors`) so an agent grepping right after `bb recon start`
  never hits a missing file. `checkpoint/` still has zero imports of
  `app.db`/Flask/`sync`.
- Added the deterministic, resumable five-stage recon pipeline
  (`app/recon_pipeline/`: `discovery`, `liveness`, `historical`, `js_miner`,
  `misconfig` stage packages plus `checkpoint` for the atomic state manifest,
  locking, and drift-detected resume engine) replacing the unresumable
  subfinder+gau-only `recon_runner.py` job for programs that need full coverage
  (the old quick job remains available). Zero AI/LLM calls anywhere in the five
  stages; every stage reaches a terminal state with AI providers unreachable.
- Added `POST/GET /programs/<pid>/recon/pipeline/...` REST routes (start,
  resume, get state, sync), matching `bb_start_recon_pipeline`/
  `bb_resume_recon_pipeline`/`bb_get_recon_pipeline`/`bb_sync_recon_pipeline` MCP
  wrappers, and a bidirectional `app/recon_pipeline/sync` bridge that pushes
  committed pipeline rows through the existing idempotent `_import_recon_entries`/
  `_import_assets` (newly shared out of `recon_runner.py`)/`_import_endpoints`
  helpers and pulls portal state into generated workspace mirrors. Added the
  additive `20260918_recon_pipeline` migration (`ReconJob.run_id/stage/resumable/
  state_seq/state_sha256/artifact_manifest_json`, `Asset.live/last_status_code/
  last_title/technologies_json/last_seen_at`).
- Componentized the program dashboard's Assets/Recon/Logs tabs into
  `app/templates/programs/tabs/_assets.html`, `_recon.html`, and the new
  `_recon_pipeline.html` (five-stage status chips, Start/Resume/Sync controls,
  a "Quick / legacy runs" section for pre-pipeline `ReconJob` rows), polling
  `state_seq` so a stale response can never roll the UI backward.
- Added `bb recon start|resume|sync|status|query` to the `bb` CLI, a deterministic
  Graphify run-summary note writer (`app/recon_pipeline/graph`), and rewrote
  `recon-agent` (synced to `.codex`/`.opencode`) to dispatch the pipeline instead
  of improvising an inline bash recon script.

- Added the shared `vuln-eval-2` autonomous vulnerability evaluation core.
- Added protected DRAFT→review→triage→remediation→retest lifecycle transitions,
  immutable TestRuns/events/drafts, field-aware profiles, typed scope precedence,
  evidence-backed severity, duplicate/root-cause checks, bounded adversarial review,
  remediation/retest records, and executive program aggregation.
- Added matching REST and thin MCP surfaces and synchronized Claude, Codex, and
  OpenCode behavioral contracts from the canonical `.claude` source.
- Added native `vulnerability-evaluator` agents/skills for all three providers,
  drift/parity fixtures, lifecycle activity UI, and separate platform/bounty outcome records.
- Added a human-readable triage narrative to `vuln-eval-2`: every evaluation now carries
  `triage_decision.reason`, `.severity_justification`, `.missing_breakdown`, and
  `.next_action`, rendered in `app/templates/findings/_tab_evaluation.html` and returned
  to every MCP/API caller. Split the merged `AMBIGUOUS_POLICY` reason code into
  `AMBIGUOUS_SCOPE` (target matched no scope rule/verified asset) and `AMBIGUOUS_POLICY`
  (policy restricts testing methods, none eligible recorded) so the hint names the real
  blocker instead of defaulting to an operator escalation.
- Fixed recon/hunter agents losing discovered attack surface between sessions: granted
  `recon-agent` the `bb_batch_add_assets`/`bb_batch_add_endpoints`/`bb_batch_add_recon` MCP
  tools and every hunter agent `bb_add_asset`/`bb_add_endpoint`/`bb_add_recon`, added
  matching persistence instructions to the agent bodies and to the portal-managed
  `CLAUDE.md` (`app/workspaces.py`) and `AGENTS.md` (`bb-init-workspace.py`) templates,
  synced `.codex`/`.opencode`, and regenerated all 21 existing program workspaces.
