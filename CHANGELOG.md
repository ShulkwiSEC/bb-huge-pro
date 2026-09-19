# Changelog

## 2026-09-19

- Fixed a `js_secret_mining` unit crash: `trufflehog3` (the Python secrets
  scanner, not the Go tool) misparses a leading `!function(...)` jQuery-style
  IIFE as a YAML tag and raises `yaml.scanner.ScannerError`, which `_run_command`
  turns into a non-retryable `UnitFailure`. `js_miner/__init__.py::execute()`
  used to let that propagate out of the whole `for item in items:` loop,
  discarding every regex-based finding already collected for other items in
  the chunk and failing the unit for one bad file. The trufflehog3 subprocess
  call is now wrapped per item: a failure is recorded as a warning and the loop
  continues. See `documentations/system/20-recon-engine.md`.

- Fixed an unhandled `IntegrityError` (500) when two near-simultaneous
  "Start Pipeline" requests raced on the same `run_id`:
  `prepare_pipeline_jobs` (`app/recon_pipeline/background.py`) now commits the
  `ReconJob` insert per run and, on a `UNIQUE constraint failed: recon_jobs.run_id`
  collision, rolls back and re-queries the row the other request just
  committed instead of raising. See `documentations/system/20-recon-engine.md`.

- Added client-side search, click-to-sort, and pagination to every recon-data
  table (assets, endpoints, and each `ReconEntry` category), all rendered through
  the shared `category_table` macro
  (`app/templates/programs/tabs/_category_table.html`): new
  `app/static/js/data-table.js` (vanilla, dependency-free, drives any
  `[data-table]` wrapper), matching compact styles in
  `app/templates/programs/detail.html`. Also fixed a pre-existing layout bug
  where `.truncate-value` on a `<td>` forced `display:block`, breaking table-cell
  layout (columns stacked instead of sitting side by side) at narrow widths.

- Added opt-in NVD CVE lookup for fingerprinted recon tech: `app/cve_lookup.py`
  (ported/adapted from a sibling project, using `requests` + an in-process 6h
  cache, no new dependency), `POST /api/v1/programs/<pid>/recon/cve-lookup`,
  and MCP tool `bb_recon_cve_lookup`. Manual per-hit lookup only, not an
  automatic scanner. See `documentations/system/20-recon-engine.md`.

- Closed a recon-workspace navigation gap for autonomous hunting agents: extended
  `.claude/skills/bb-huge/references/bb-recon.md` with an "Agent Workspace
  Navigation" section — the six agent recon mirror files
  (`discovery/subdomains.jsonl`, `liveness/live_hosts.jsonl`,
  `historical/urls.jsonl`, `js_miner/endpoints.jsonl`, `js_miner/secrets.jsonl`,
  `misconfigs/cloud_assets.jsonl`), grep/rg/jq/head/tail one-liners in place of
  bulk-reading a `.jsonl` file, how to consume `recommended_next_actions` /
  `recon/NEXT_ACTIONS.generated.md` (the Smart Tips feature from the previous
  entry), target prioritization (live fingerprinted hosts + Smart-Tip matches
  over generic subdomain lists), and 403/429 handling — all pointing back to
  existing `.claude/rules/dynamic-prompts.md`/`orchestration.md`/`scriptkid.md`
  rather than restating them. Added a matching short pointer to
  `programs/CLAUDE.md`/`programs/AGENTS.md`, and a new idempotent
  `merge_recon_navigation_block` in `bb-init-workspace.py` (same pattern as the
  existing continuity/script-library/specialist-pipeline blocks) wired into
  `render_agents_md`/`render_claude_local` for new workspaces and into the
  existing-file update path for `AGENTS.md`/`CLAUDE.local.md` so a re-run picks
  it up without touching hand-written content. Synced to `.codex/`/`.opencode/`
  and bulk-applied to all 22 real program workspaces under `programs/<slug>/`
  (their own per-workspace git repos, not this repo's git — left uncommitted
  pending operator authorization per `.claude/rules/memory.md`). New test:
  `tests/test_init_workspace.py` (idempotency + selftest subprocess check).

## 2026-09-19

- Added a Smart Tips / recommended-next-actions engine for the recon pipeline
  (`app/recon_tips.py::generate_tips`): a short fixed list of pattern → tip
  detectors over the six agent recon mirror files (`/api/...` route in
  `js_miner/endpoints.jsonl` → content-discovery tip, `?url=`/`?redirect=` in
  `historical/urls.jsonl` → SSRF/open-redirect tip, plus secret/cloud-misconfig
  detectors from the same mirror data). Every tip is gated against the
  program's stored `TargetContext.data.policy.prohibited_testing_methods`:
  a prohibited category (e.g. `automated_scanners`) rewrites the tip to a
  manual-equivalent action instead of naming an automated tool, and a program
  with no stored policy fails closed to the manual phrasing. Wired into
  `GET /programs/<id>/brief` (`recommended_next_actions` field, thin
  `bb_get_program_brief` MCP passthrough) and into `write_agent_mirror()`,
  which now also regenerates `programs/<slug>/recon/NEXT_ACTIONS.generated.md`
  alongside `RECON_INDEX.generated.md`.

## 2026-09-18

- Recon pipeline: fixed the tool dependency/capture/exit-code bugs behind the
  "SKIPPED"/"DONE BUT 0 ROWS" pipeline symptoms. `checkpoint/state.py::_binary`
  (the single choke point every stage resolves tools through) only searched the
  inherited `PATH`, which excludes the go/pipx/cargo install dirs on this host
  under the systemd unit's stripped PATH (`.venv/bin` + base `/usr/...` dirs
  only, confirmed via `/proc/<pid>/environ`) — subfinder/dnsx/katana/gau/
  waybackurls/assetfinder live in `~/.go/bin`, trufflehog3 in `~/.local/bin`,
  neither on that PATH. `_binary` now also searches a small fixed list of known
  install dirs (`~/go/bin`, `~/.go/bin`, `/root/go/bin`, `/usr/local/go/bin`,
  `~/.cargo/bin`, `~/.local/bin` + base system dirs) via `shutil.which(name,
  path=...)`. Kept (did not drop) the pre-existing `httpx` special case: Kali's
  `/usr/bin/httpx` is an unrelated Python HTTP client CLI that would otherwise
  shadow ProjectDiscovery's go-installed `httpx` in a plain PATH-ordered search.
  Also closed the silent-skip gap: `_initialize_stage` now logs an
  `"ERROR: Binary not found: <tool>"` activity event for every missing tool at
  stage-init time, so a tool that never gets a unit to run (e.g. downstream of
  an empty input) still surfaces instead of vanishing.
  Separately, a runtime crash (e.g. a real invocation of `amass` failing because
  the Kali package wrapper's first-run `sudo libpostal_data download` has no TTY
  under systemd — confirmed live, non-retryable, exit 1) leaves a stage
  `completed_with_errors`, not `failed` — no code path actually sets a stage's
  status to the literal `"failed"` today. `completed_with_errors` used to render
  as "Done" in the pipeline grid (`app/routes/programs.py`), identical to a
  fully clean run, hiding the crash. Added `stage_display_status()` (pure,
  tested) to `checkpoint/state.py`: `completed`→Done, `completed_with_errors`/
  `failed`→Failed, `blocked_scope`/`blocked_drift`→Skipped — distinct from the
  existing per-tool "Skipped" label for a genuinely missing binary.
  What was NOT a bug: `_run_command`'s stdout capture (`process.communicate()`
  → `.parts/<stage>/<seq>.jsonl` → `_materialize`) already worked correctly;
  confirmed with real subfinder (37,622 rows), dnsx+httpx (114+ real committed
  chunks), and katana (real captured URL) runs against a live target after the
  PATH fix. "DONE BUT 0 ROWS" on httpx/nuclei was liveness/historical/misconfig
  correctly reporting zero input, cascading from a genuinely empty upstream
  stage — not a lost-buffer bug. Tests:
  `tests/test_recon_pipeline.py::BinaryResolutionTest`,
  `::StageDisplayStatusTest`.

- Fixed `bb recon query` returning "No matching nodes found" for real recon
  data: graphify's `.json` extractor skips data-shaped JSON and there is no
  `.jsonl` extractor at all, so the agent JSONL mirrors never produced graph
  nodes in any directory layout. `write_agent_mirror` (`app/recon_pipeline/sync`)
  now also regenerates `programs/<slug>/recon/RECON_INDEX.generated.md` — one
  Markdown heading per discovered host/URL/bundle, which graphify's markdown
  extractor does turn into real nodes — and best-effort auto-reindexes it into
  an isolated `programs/<slug>/recon/graphify-out/graph.json` after every
  stage materializes (fails open if `graphify` isn't installed). Added
  `bb recon query "<q>" --program <id>` to read that per-program graph instead
  of the shared repo-wide one. Deliberately scoped the auto-index to `recon/`,
  not the workspace root: `programs/<slug>/graphify-out` is a symlink back to
  the single shared `graphify-out/` (`ensure_program_workspace`), and indexing
  the workspace root would have silently overwritten that shared, all-programs
  graph with a one-program view on every pipeline stage. See
  `documentations/system/20-recon-engine.md` "Graphify / Obsidian mapping".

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
