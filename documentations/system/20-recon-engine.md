---
title: "20 — Recon engine (deterministic, resumable pipeline)"
tags:
  - Recon
  - Policy & Scope
  - Architecture
---

# 20 — Recon engine (deterministic, resumable pipeline)

The full design lived in `tmp/recon-engine-specs/00-*.md` through `04-*.md` during
the build; this file is the condensed, shipped-behavior version. Read it before
touching `app/pipelines/`, the `/recon/pipeline/*` routes, or `bb recon`.

## Why this exists

`app/pipelines/recon/automatic_scripts.py`'s original background job ran exactly `subfinder` + `gau`
with no checkpointing — a crash or restart meant starting over. This pipeline
replaces that gap with five checkpointed stages while keeping `automatic_scripts.py`
as the "quick/legacy" restart path for programs that don't need the full
pipeline. Legacy job records remain visible inside the unified pipeline log view.

## The 90/10 split (non-negotiable)

Discovery, liveness, historical URL mining, JS secret extraction, and misconfig
scanning are **100% deterministic Python + subprocess** — zero AI/LLM calls
anywhere in that path. The pipeline must reach a terminal state on every stage
with every AI provider unreachable; `tests/test_recon_pipeline.py::test_no_ai_environment_is_required`
proves this by stripping `OPENAI_*`/`ANTHROPIC_*`/`GEMINI_*` env vars and running
all five stages to completion. AI is restricted to two decoupled, on-demand
helpers that are never on the critical path: (1) `bb recon query` — a thin
`graphify query` wrapper, no pipeline state footprint at all — and (2) a
Stage-4b JS-candidate triage side-channel, dispatched as the `js-recon-hunter`
specialist (see "Start from the pipeline's own JS stage" in
`.opencode/agents/js-recon-hunter.md`): it reads only the already-`completed`
`js-findings.jsonl` as its starting inventory, then runs its own deeper,
user-triggered passes (historical JS via Wayback/`waymore`, beautified
extraction, browser-rendered JIT/chunk discovery) and persists results through
the normal Portal path (`bb_log_observation`/`bb_add_endpoint`/etc.), not a
pipeline-owned output file — it cannot change a stage's status, a run's
status, or the resume cursor. Neither helper is scheduled work; both are
user-triggered, and the deterministic backbone ships without them.

## Module layout

```
app/pipelines/
  checkpoint/       state schema, atomic manifest (load_state/mutate_state),
                    locks (exec lease + state mutex), ScopeGuard, drift
                    detection, and the resume/execute engine (checkpoint/state.py
                    + checkpoint/executor.py)
  background.py     Flask background-thread adapter
  __init__.py       public API: create_run, execute_run, load_state, mutate_state,
                     parse_scope_entries, ExecutorBusy/PipelineError/ScopeBlocked
  recon/
    automatic_scripts.py  quick subfinder/gau restart job
    tips.py               policy-gated next actions from recon mirrors
    discovery/            Stage 1 — subfinder/amass/assetfinder/chaos
    liveness/             Stage 2 — dnsx + httpx
    historical/           Stage 3 — katana/gau/waybackurls/CDX
    js_miner/             Stage 4 — JS fetch + regex/entropy + trufflehog3
    misconfig/            Stage 5 — nuclei, exactly one pass
    sync/                 bidirectional pipeline JSONL <-> portal DB bridge
    graph/                deterministic Graphify/Obsidian run-summary note writer
```

Each of the five stage packages exposes exactly two functions: `build_input(state,
run_dir, snapshot_guard) -> (relative_path, rows, units)` (what to run) and
`execute(state_path, unit, items) -> UnitResult` (how to run one committed work
unit). `checkpoint/executor.py` owns everything stage-agnostic — chunking,
commit/fail/reconcile, drift checks, the executor lease, and aggregation — and
never encodes a tool invocation itself. This split is a structural refactor of
one working 995-line `engine.py`, not a rewrite of its semantics: the state
schema, on-disk layout, and resumability guarantees below are unchanged from the
original design.

## State machine (per `(program, target)` run)

One JSON manifest per run at `programs/<slug>/pipelines/.state/<run_id>.json`,
schema-versioned and mutated only through `mutate_state` (atomic write + `state_seq`
bump under a short file lock). Stage statuses: `pending`, `running`,
`waiting_rate_limit`, `completed`, `completed_with_errors`, `failed`,
`blocked_scope`, `blocked_drift`. A run is `completed` only when every stage is
`completed`.

**Work-unit commit protocol (the resumability contract):** each stage partitions
its frozen input snapshot into numbered work units. A unit's tool output goes to
a `.tmp` part file first; only after fsync+rename+state-commit is it
`committed`. Resume never re-invokes a committed unit — it replays only the
current uncommitted one, verified by content hash before adoption (an orphan
part with a matching hash is adopted without replay; a mismatched one is
quarantined and the unit re-run). `tests/test_recon_pipeline.py` proves this
directly: kill mid-unit, reload, resume, assert no double-invocation
(`test_every_stage_resumes_without_reinvoking_committed_units`), a simulated 429
with `Retry-After` backs off without losing state
(`test_retry_after_orphan_reconciliation_and_executor_lease`), a concurrent
second `execute_run` attaches instead of double-running (same test, via the
executor lease), an orphan part is adopted only after hash verification
(`test_hash_verified_orphan_is_adopted_without_replay`), scope narrowing blocks
cleanly (`test_scope_narrowing_blocks_without_erroring`), and drift is fail-closed
until an explicit override (`test_drift_blocks_resume_until_operator_override`).

**Drift detection:** resume re-hashes the frozen input snapshot and the
toolchain fingerprint (binary path/version + argv shape) before executing
another unit. A mismatch sets `blocked_drift` and stops; only `drift_override=True`
(an explicit operator/agent decision, never automatic) proceeds, recorded in
`state["drift_overrides"]`.

**Scope:** a run's authorized scope is frozen at start (`inputs/scope.snapshot.json`,
hashed into `scope_snapshot_sha256`). Every resume intersects that frozen
snapshot with the *current* program scope — scope can only narrow a running
pipeline, never widen it back to something the operator removed.

## Portal sync (bidirectional, idempotent, zero-touch)

`app/pipelines/recon/sync/__init__.py`:

- **Push** (workspace → DB): reads committed discovery/liveness/historical-URL
  parts beyond each kind's `sync.push.<kind>` high-water mark, maps them through
  the existing dedup helpers in `app/routes/api.py` — `_import_recon_entries`,
  the newly-shared `_import_assets` (promoted out of `app/pipelines/recon/automatic_scripts.py`, now
  used by both the quick-recon job and the pipeline), and `_import_endpoints` —
  then advances the cursor only after the DB commit succeeds. Running push twice
  in a row is a no-op the second time (`tests/test_recon_sync.py::test_push_pull_replay_and_generated_mirror_repair`).
- **Pull** (DB → workspace): regenerates `recon/portal-{recon,assets,endpoints}.generated.jsonl`,
  `recon/pipeline-status.generated.md`, and `scope.generated.yaml` — clearly
  marked generated files, repaired on every pull even if hand-tampered.
- Stage 4/5 (`js-findings.jsonl`, `misconfig.jsonl`) sync as **run-level artifact
  metadata only** (path, hash, count, status) onto the `ReconJob` row — never
  auto-promoted into `Observation`/`Hypothesis`/`Finding`. That stays a hunter's
  manual-verification job per `.opencode/rules/scriptkid.md`.
- When a push leaves the run in a terminal state, sync also writes the Graphify
  run-summary note (see below) and returns `"vault_rebuild_needed": true` so the
  caller runs `memory/rebuild.sh` — the write itself never shells out or calls
  an LLM.

**Auto-sync trigger (no manual `bb recon sync` needed for normal operation):**
`checkpoint/executor.py::execute_run` takes an optional `on_progress(stage, event)`
callback, fired right after `_commit_unit` (`event="commit"`) and right after a
stage's `_materialize` (`event="materialize"`). `checkpoint/` stays
infrastructure-agnostic — it only invokes the opaque callback, never imports
`app.db`/Flask/`sync` itself (verify with
`grep -rn "app\.db\|from flask\|sync" app/pipelines/checkpoint/*.py`).
`background.py::run_pipeline_job` — the single choke point both the UI and the
API/CLI funnel into via `_start_pipeline_thread` — builds the real callback: it
calls `push_pipeline` on every `commit` (cheap and cursor-based, so calling it
often just pushes whatever is newly available and no-ops otherwise) and
`write_agent_mirror` on every `materialize`. `POST .../pipeline/<run_id>/sync`
and `bb recon sync` still work for an explicit forced resync or a `pull`, but
are optional for normal operation now — the dashboard's sync button is labeled
"Force resync" for this reason.

Both callback effects are safe under interruption without extra plumbing: push's
per-kind cursor already only advances after its DB batch commits, and the agent
mirror is always a full atomic rewrite of the merged, deduped file (never a
partial append) — so a crash or an operator pause mid-callback leaves at most a
*stale* mirror/cursor, never a corrupt or duplicated one. Resuming just re-fires
the same idempotent operations from wherever they left off
(`tests/test_recon_sync.py::test_kill_mid_auto_sync_callback_then_resume_produces_no_duplicates`).
`pause_requested` is checked between units, not inside a callback, so a pause
during an in-flight auto-sync call simply lets that call finish before the next
`_pause_if_requested` check stops the run.

**Agent-facing mirror tree (`write_agent_mirror`, `ensure_agent_mirrors`):**
alongside the run-scoped `programs/<slug>/pipelines/<run_id>/{discovery,liveness,urls,js-findings,misconfig}.jsonl`
(unchanged — that layout is the resumability/drift source of truth), sync also
maintains a second, **cumulative, cross-run** mirror at `programs/<slug>/recon/`:

```
discovery/subdomains.jsonl      <- discovery stage rows, keyed by value
liveness/live_hosts.jsonl       <- liveness stage rows, keyed by identifier
historical/urls.jsonl           <- historical_urls stage rows, keyed by (identifier, path, protocol)
js_miner/endpoints.jsonl        <- js_secret_mining rows where kind == endpoint_candidate, keyed by (bundle_url, path)
js_miner/secrets.jsonl          <- js_secret_mining rows where kind == secret_candidate, keyed by (bundle_url, pattern, excerpt_redacted)
misconfigs/cloud_assets.jsonl   <- misconfig_scan rows, keyed by (template-id, host)
```

`ensure_agent_mirrors` scaffolds all six files (empty) the moment a run is
prepared (`background.py::prepare_pipeline_jobs`), so an agent that greps
`js_miner/secrets.jsonl` right after `bb recon start` never hits "no such file".
`write_agent_mirror(program, state_path, stage)` reads the stage's just-`_materialize`d
run-scoped output file, merges each row into the existing cumulative mirror file
by natural key (`dict.setdefault` — first write for a key wins, re-running the
same target or re-firing the callback never duplicates a line), and atomically
rewrites the whole mirror file with `_atomic_write`
(`tests/test_recon_sync.py::test_mirror_tree_dedups_across_a_resumed_run`).

`prepare_pipeline_jobs` commits the `ReconJob` insert per run instead of once at
the end of the loop, so a duplicate "Start Pipeline" click racing on the same
`run_id` (the on-disk state file makes `create_scope_runs` idempotent per
target — see `create_run` in `checkpoint/state.py`) catches the resulting
sqlite `IntegrityError`, rolls back, and re-queries the row the other request
just committed instead of raising a 500
(`tests/test_recon_sync.py::ReconPipelineJobRaceTest`).

`ReconJob` (existing model) gained `run_id`, `stage`, `resumable`, `state_seq`,
`state_sha256`, `artifact_manifest_json` via the additive migration
`20260918_recon_pipeline` in `app/migrations.py`. `Asset` gained `live`,
`last_status_code`, `last_title`, `technologies_json`, `last_seen_at` in the same
migration, populated by `_import_assets`.

## REST + MCP surface

Five routes under `/api/v1/programs/<pid>/recon/pipeline/...` (`start`,
`<run_id>/pause`, `<run_id>/resume`, `<run_id>` GET, `<run_id>/sync`), all behind the existing
`@api_key_required` gate — see `app/routes/api.py`. Matching thin MCP wrappers in
`mcp_server.py`: `bb_start_recon_pipeline`, `bb_resume_recon_pipeline`,
`bb_get_recon_pipeline`, `bb_sync_recon_pipeline`. Session-authed UI equivalents
live in `app/routes/programs.py` (`start_pipeline`, `resume_pipeline`,
`pause_pipeline`, `sync_pipeline_run`, `pipeline_state`) for the dashboard tab below.

## CVE lookup (opt-in, manual)

`POST /api/v1/programs/<pid>/recon/cve-lookup` (`app/routes/api.py`,
`app/services/cve_lookup.py`) takes `{"tech": "nginx", "version": "1.18.0"}` or
`{"recon_entry_id": <id>}` and returns NVD CVEs (score >= 7.0 or HIGH/CRITICAL)
matching that tech/version, via the NVD CVE 2.0 API with a 6h in-process cache.
MCP wrapper: `bb_recon_cve_lookup`. This is a lookup tool the recon agent calls
per fingerprinted hit — never an automatic background scan, per
`.opencode/rules/scriptkid.md`. Results are not persisted; call it again to refresh.

## Dashboard

`app/templates/programs/detail.html` renders the Home pipeline table from
`programs/tabs/_pipeline_table.html` and the asset, endpoint, domain, and
technology tabs from `programs/tabs/_program_data_tabs.html`. The pipeline view polls its
own `GET .../pipeline/<run_id>/state` endpoint and only redraws on a **higher**
`state_seq` than what's displayed — a stale response can never roll the UI
backward.

## CLI

`bb recon start|resume|sync|status|query` in `.opencode/skills/bb-huge/scripts/bb.py`
(same `BB_HUGE_URL`/`DEV_KEY` contract as every other `bb` command). `start`,
`resume`, and `sync` are thin HTTP clients against the four routes above.
`status --run-id <id>` GETs and renders one run's full state; `status` without
`--run-id` reads the generated `recon/pipeline-status.generated.md` mirror for a
quick per-program run list (no new route). `query "<question>"` shells out to
`graphify query` directly — it is the one command with zero pipeline-state
footprint, matching the 90/10 split.

`query` also takes an optional `--program <id>`, which points it at that
program's own recon graph (`programs/<slug>/recon/graphify-out/graph.json`)
instead of the shared repo-wide one — see "Graphify / Obsidian mapping" below
for why recon data needs a graph of its own.

```
$ bb recon start --program 7
$ bb recon status --program 7 --run-id example-com-20260918-120301-97a7d10e
run example-com-20260918-120301-97a7d10e  status=running  state_seq=20  target=example.com
  discovery          completed            3/3 units
  liveness           running              0/1 units
  historical_urls    pending              0/0 units
  js_secret_mining   pending              0/0 units
  misconfig_scan     pending              0/0 units
  push: assets=chunk 0, endpoints=chunk 0, recon=chunk 0
  pull: never
$ bb recon sync --program 7 --run-id example-com-20260918-120301-97a7d10e --direction both
```

## Graphify / Obsidian mapping

Raw per-run JSONL never becomes individual vault notes (that would be exactly
the "dumping the vault" anti-pattern `.opencode/rules/memory.md` warns against).
`app/pipelines/recon/graph/write_run_summary` writes one deterministic, zero-AI
Markdown note per run to `memory/programs/<slug>/recon/<run_id>-summary.md`
with stable frontmatter (`id: recon-run:<slug>:<run_id>`) and `[[wikilinks]]` to
any detected technologies. `tests/test_recon_graph.py` proves the note is
deterministic and idempotent (re-running produces byte-identical output).

**Known gap (unchanged by this feature):** `memory/programs/` is git-ignored
(private per-program notes), and `graphify update .` (`memory/rebuild.sh`)
walks the repo respecting `.gitignore`, so the run-summary note above does not
surface in the shared, repo-wide `graphify query` — verified during this work
that `memory/technologies/` (tracked) indexes fine while
`memory/programs/<slug>/*.md` (git-ignored) does not. This is a deliberate
scope boundary (`.opencode/rules/memory.md`: "Private program workspaces remain
excluded"), not a bug to fix by widening the shared graph to private data.

**Per-program recon graph (`bb recon query --program <id>`):** the six agent
JSONL mirrors (`AGENT_MIRROR_FILES` in `app/pipelines/recon/sync`) are
data-shaped JSON arrays — graphify's own `.json` extractor deliberately skips
those (`graphify/extractors/json_config.py`, config/manifest files only), and
there is no `.jsonl` extractor at all (`graphify/detect.py` `CODE_EXTENSIONS`).
So `write_agent_mirror()` also regenerates
`programs/<slug>/recon/RECON_INDEX.generated.md`: one `##` heading per JSONL
category and one `###` heading per unique host/URL/bundle inside it (capped at
500 headings/category, 10 detail bullets/heading). Markdown headings *are*
real graphify nodes (`graphify/extractors/markdown.py`), so this turns every
discovered subdomain/live host/URL/JS-endpoint/secret-bundle/misconfig host
into something `graphify query "<host>"` can actually find.

That index is then auto-reindexed (`_reindex_program_graph`, best-effort,
fails open if `graphify` isn't on PATH) into
`programs/<slug>/recon/graphify-out/graph.json` after every stage
materializes — no manual `graphify update`/`memory/rebuild.sh` step needed.
This is scoped to `recon/`, not the program workspace root, on purpose:
`bb-init-workspace.py`/`ensure_program_workspace` symlinks
`programs/<slug>/graphify-out` back to the single shared root
`graphify-out/` (so `graphify query` resolves the same file whether run from
the repo root or from inside a program — see `.opencode/rules/memory.md`).
Running `graphify update` against the workspace root would silently overwrite
that shared, all-programs graph with a one-program view on every pipeline
stage; `recon/` has no such symlink, so its `graphify-out/` is a genuinely
isolated directory. `bb recon query <question>` (no `--program`) is unchanged
and still reads the shared root graph.

## Smart Tips (recommended next actions)

`app/pipelines/recon/tips.py::generate_tips(recon_dir, policy)` is a pure function — a
short fixed list of pattern → tip mappings, not a rule engine — that parses
the six agent mirror files above and returns concrete, tool-specific
next-action tips: an `/api/...` path in `js_miner/endpoints.jsonl` yields a
content-discovery tip, a `?url=`/`?redirect=` path in `historical/urls.jsonl`
yields an SSRF/open-redirect tip, and (same cost, same data) a row in
`js_miner/secrets.jsonl` or `misconfigs/cloud_assets.jsonl` yields an
exposed-secret / cloud-misconfig tip.

Every tip is policy-gated against the program's `TargetContext.data.policy`
(`prohibited_testing_methods`, e.g. `"automated_scanners"`). `_gate()` fails
closed like the scope guard: no stored policy at all, or the category is
explicitly prohibited, both fall back to a manual-equivalent phrasing that
never names an automated tool (ffuf/gobuster/nuclei/...) — the lead is never
silently dropped, only reworded to a policy-compliant next step.

Two injection points, both driven by the same `generate_tips()` call:

- `GET /programs/<id>/brief` (`app/routes/api.py::get_program_brief`) adds a
  `"recommended_next_actions"` field, computed from
  `ensure_program_workspace(program) / "recon"` and the program's stored
  policy on every call — this is the standard context-load call every agent
  already makes at session start. `mcp_server.py`'s `bb_get_program_brief` is
  a pure `api_get` passthrough, so it needed no dispatch change, only a
  description update naming the new field.
- `write_agent_mirror()` also calls `_write_next_actions_md()` (same place it
  regenerates `RECON_INDEX.generated.md`), writing
  `programs/<slug>/recon/NEXT_ACTIONS.generated.md` so an agent can `cat` it
  without an MCP round-trip
  (`.opencode/agent-memory/lead-orchestrator/feedback_agent_file_interface.md`).
  Only written when there is at least one tip (same "skip if nothing to say"
  convention as `RECON_INDEX.generated.md`).

Tests: `tests/test_recon_tips.py` (pure detector + policy-gate unit tests) and
`tests/test_api.py::test_program_brief_includes_policy_gated_recon_tips`
(API-level, asserts the field is present and never names `ffuf`).

## Known operational constraints

- `checkpoint/state.py::_binary(name)` is the single choke point every stage
  resolves a tool binary through. It searches the inherited `PATH` plus a
  small fixed list of known install dirs (`~/go/bin`, `~/.go/bin`,
  `/root/go/bin`, `/usr/local/go/bin`, `~/.cargo/bin`, `~/.local/bin`, base
  system dirs) — a service-manager PATH commonly excludes the per-user
  go/pipx/cargo dirs these tools install to. `httpx` keeps an explicit
  `~/.go/bin/httpx` preference: on Kali, `/usr/bin/httpx` is an unrelated
  Python HTTP client CLI, not ProjectDiscovery's, and would otherwise shadow
  it in a plain PATH-ordered search. A tool that fingerprints as missing at
  stage-init logs `"ERROR: Binary not found: <tool>"` to the activity feed
  immediately, even if the stage never gets a unit to run it (e.g. empty
  upstream input) — it no longer silently renders as "Skipped" with no trace.
- A crashed/erroring tool run (non-retryable `UnitFailure`, e.g. a wrapped
  binary exiting non-zero) leaves its stage `completed_with_errors` — no
  runtime path sets a stage's status to the literal `"failed"` today, since
  `_fail_unit` keeps the stage `"running"` for the remaining units on a
  non-retryable failure. `stage_display_status()` maps both
  `completed_with_errors` and `failed` to a "Failed" UI label, distinct from a
  clean "Done" (`completed`) and from a blocked stage ("Skipped":
  `blocked_scope`/`blocked_drift`) — the real stderr is already recorded in
  `stage["errors"]`/`state["activity"]` per unit.
- `js_miner/__init__.py::execute()` isolates the per-item `trufflehog3`
  subprocess call: a crash on one JS bundle (e.g. `trufflehog3`'s PyYAML
  parser choking on a leading `!function(...)` IIFE) is caught as `UnitFailure`
  and recorded as a unit warning, not raised — it does not discard the regex
  (`ENDPOINT_RE`/`SECRET_PATTERNS`) rows already collected for every other item
  in the chunk, and does not fail the whole unit non-retryably for one bad file.
- Nuclei runs exactly one severity-filtered pass (`critical,high,medium`,
  `-c 15 -rl 100`) per run; there is no "rerun with higher intensity" — start a
  new run instead. This is deliberate (see
  `.opencode/agent-memory/lead-orchestrator/feedback_recon_agent_scan_intensity.md`).
- The pipeline only ever targets assets already in-scope; discovery output that
  expands the attack surface is recon evidence to review, not automatic scope
  expansion.
- Secrets are redacted before being committed to any JSONL; raw candidate values
  are never sent to AI, matching `.opencode/rules/reporting.md`'s evidence-hygiene
  discipline.


## 2026-11-17 update: richer probes, port stage, dossier, autopilot

- **Default stages** are `DEFAULT_STAGES` = discovery, liveness, **cve_match**, **cve_verify**,
  **port_scan**, historical_urls, js_secret_mining. `misconfig_scan` (nuclei) stays registered in `STAGES` but is **opt-in**
  (pass an explicit workflow containing it): it costs more time/CPU than everything else combined.
  Runs created before this change keep their own `stage_order` and still resume; a default
  `start` attaches to an active legacy run instead of erroring.
- **Liveness** now emits one row per candidate host, live or not: `live`, `resolved`, `server`,
  `ips`, `cname`, `cdn`, `tls`, `content_length`, `response_ms`, `favicon`, `body_md5`,
  `screenshot` (httpx `-ss` via system Chrome, under `<run>/httpx/screenshot/`, disable with
  `BB_RECON_SCREENSHOTS=0`) and `flags` (`takeover-candidate:<svc>`, `default-page`,
  `interesting-name`, `auth-required`, `forbidden`, `expired-cert`). Downstream stages only use
  `live` rows. The row is mirrored to `Asset.probe_json` / `first_live_at` (migration
  `20261117_asset_probe`); the agent mirror `liveness/live_hosts.jsonl` is latest-wins.
- **port_scan** (naabu, top-100, connect scan, `-exclude-cdn`; httpx on non-80/443 hits) is an
  *active* stage gated by `scripts/tool_policy.py` (`checkpoint/policy.py`): without explicit
  scanning permission in the program rules it is **skipped** with the quoted reason; with
  permission it runs at the policy rate (`state["policy"]["port_scan"]["rate"]`, default cap 25 rps).
  `BB_PORTS_TOP` overrides the port count.
- **Dossier**: `recon/dossier.json` + `recon/DOSSIER.md` (newest probe per host across runs, ports
  attached, live first), rebuilt after liveness/port_scan; the diff against the previous dossier
  fires the `recon.changes` webhook event (new live hosts, hosts that went down, new ports, new
  flags; never on the first build). API: `GET /api/v1/programs/<pid>/recon/dossier?live=1&flag=`,
  MCP: `bb_get_recon_dossier`.
- **Autopilot** (`app/pipelines/scheduler.py`, off by default): `BB_AUTORECON=1` resumes runs left
  running by a restart and re-runs recon for programs that already ran once every
  `BB_AUTORECON_INTERVAL_HOURS` (24); `BB_AUTORECON_NEW=1` also starts never-run programs. It uses
  the same entry points as the UI, so the policy gate and scope freezing apply.
- Tests: `tests/test_recon_enrichment.py` (flags, row parsing, policy gate, dossier diff, scheduler).

### CVE candidates and targeted verification (2026-11-17)

Deliberately slow and narrow, never a template sweep.

- **`cve_match`** (passive, not gated, never touches the target): `app/services/cve_match.py` turns
  `httpx` tech (`Nginx:1.18.0`) and the `Server` header into (vendor, product, version) via a small
  exact `CPE_MAP`, pulls that product's HIGH/CRITICAL CVEs from NVD once (`virtualMatchString`,
  cached 24 h in `instance/cve_cache/`, ~6.5 s between calls, 0.7 s with `NVD_API_KEY`) and matches
  the version **locally** against NVD's `versionStart/End` ranges and pinned versions. Precision
  rules: no version, non-numeric version (`7.4p1`), unmapped product or unparsable bound = no
  match. NVD errors/throttling raise a retryable unit failure and are never cached as "clean".
  Output `cves.jsonl`: one row per (host, product, CVE) plus the installed nuclei template path.
  Check: nginx 1.18.0 -> CVE-2021-23017 and 4 more; nginx 1.27.4 -> none.
- **`cve_verify`** (active, **policy-gated**, skipped unless the program explicitly permits scanning):
  runs only the nuclei templates of CVEs that `cve_match` tied to that host's exact version, `-c 1`,
  at most 5 req/s (`MAX_RATE`), one host at a time. A host with no template-backed candidate is never
  contacted. Output `cve-verified.jsonl`: `verified` true (nuclei matched) or false (tested, no match).
- The **dossier** carries `cves` per host (confirmed first, then by CVSS; `verified` is `null` for
  unverified candidates) and the diff adds `new_cves` / `newly_verified`; the Assets subdomain table
  shows them as chips (red + tick = confirmed, amber = version match only).

## Hunt knowledge graph (recon_graph)

`app/services/recon_graph.py` (schema v9, `GRAPH_SCHEMA_VERSION`) builds one per-program graph in the
existing `TargetEntity` / `TargetRelationship` tables. It used to be a wiki: edges said "these two things
are related" (`contains`, `mentions_host`, `supports`). It is now a typed knowledge graph: every edge is a
directional fact with a registered predicate, properties, provenance, a numeric confidence, a derivation
and a validity window. The vocabulary lives in `app/services/graph_ontology.py` (pure Python, no Flask, no
DB); `graph_ingest.py` holds the HTTP-pair adapter and `graph_infer.py` holds the inference rules and the
chain walker. The principles (Graphiti/Zep: episodes with provenance, bi-temporal edges, deterministic
entity resolution, a custom typed ontology; MulVAL: inferred facts cite their premises) are applied to the
SQLite/JSONL design. No graph database was added.

Example facts the graph states (acme-demo fixture, see the worked example below):

```
GET api.acme-demo.test/v2/profile/lookup  -LEAKS_FIELD_FROM_INPUT{input: username, leaks: uuid}->  data_field:uuid
data_field:uuid  -SATISFIES_REQUIRED_PARAM{target_param: uuid, impact: bypasses_guessability}->  POST account.acme-demo.test/api/account/recover/confirm
lookup  -ENABLES_CROSS_HOST_CHAIN{from_host: api.acme-demo.test, to_host: account.acme-demo.test}->  confirm
confirm  -COMPLETES_ATTACK_CHAIN{technique: recovery_identifier_abuse, outcome: 0-Click ATO}->  outcome:0-click-ato
host:api.acme-demo.test  -BACKS{role: api_backend}->  host:account.acme-demo.test
```

### Two graphs, do not confuse them

| | hunt graph (this section) | graphify |
|---|---|---|
| store | SQLite `target_entities` / `target_relationships`, mirrored to `recon/GRAPH.generated.{jsonl,md}` | `graphify-out/graph.json` (vault + code) |
| scope | one program, typed facts | repo-wide wiki/code graph |
| query | `bb_graph_query`, `bb hunt-graph`, Portal Graph tab | `graphify query`, `bb graph`, `bb recon query` |

`rebuild_graph` writes the program's Graphify export under `recon/GRAPH.graphify.json`.
The rebuild result retains `merged_into_shared: false`. Approved shared knowledge is
published from its own manifest. The legacy repository-wide Graphify index is an operator surface.

### Node classes

`KIND_CLASS` maps a node kind to a class. A predicate's domain or range may name a kind, a class or `*`.
Kinds not in the table (ReconEntry categories `credential`, `other`) get class `other` and are only accepted
by `*` ranges.

Recon signals are joined to the hunt, not left on their bookkeeping `recon_entry` node (`_link_recon_signal`): a
`technology` entry is the `tech:<name>` node (the same entity asset probes create) with `host -runs-> tech` for each
host its notes/source name; an `endpoint` entry (`[METHOD] [https://host]/path`) becomes `endpoint:METHOD host/path`
with `host -serves-> endpoint` (GET is assumed and flagged `method_assumed` when no method is given and no single
existing endpoint matches); `parameter` / `credential` / `other` entries get `OBSERVED_ON` to each named host.
All are `inferred` (host taken from free text). No resolvable host means no semantic edge, so the node shows in the
unlinked queue. In that queue an edge counts as linkage only when neither end is a provenance/meta node, so
`recon_entry -identifies->` and `learning_event -records_action->` no longer hide an unconnected signal or action.
A technique cited by a hypothesis resolves to one node per weakness: a CWE-looking `weakness_hint` uses
`technique:cwe-<n>` like `Hypothesis.cwe`, and the chain technique links to its CWE node with `IMPLEMENTS_WEAKNESS`.

| class | kinds | canonical key |
|---|---|---|
| host | host, asset | `norm_host()` (file-extension denylist: `main.js`, `robots.txt` are not hosts) |
| endpoint | endpoint | `METHOD host/path`; pair-derived paths are templated (digits, UUID, hex>=16 become `{id}`), the query string never enters the key |
| data_field | data_field | `field_key(name)`, see below. Names only, never values |
| technique | technique | slug (`recovery_identifier_abuse`, `cwe-640`) |
| outcome | outcome | `slug(label)` (`0-click-ato`), metadata `label`, `severity` 1-10 |
| claim | hypothesis, finding | id |
| identity | identity, auth_session | id |
| evidence | artifact, webhook_callback, observation | id |
| webhook / action | webhook / next_action | id |
| signal | cve, takeover, vuln, secret, port, tech, ip, js_bundle, parameter | as before |
| provenance | recon_record, source_artifact, collection, recon_entry, pipeline_job, pipeline_artifact | exempt from the unlinked queue |
| meta | program, learning_event, actor, knowledge_source, relationship | exempt from the unlinked queue |

Chains are NOT nodes. A chain is a query-time path over `ENABLES_*` and `COMPLETES_ATTACK_CHAIN` edges with
a stable `chain_id = "c_" + sha1(ordered edge ids)[:10]`.

### Field classes and the key rule (entity resolution)

Entity resolution is deterministic key equality; near matches are never merged. `field_key(name)` returns
`(key, semantic_class)`:

1. Normalise camelCase, kebab and spaces to lower snake case.
2. If the whole name is an alias of a class, the key IS the class (`userUuid`, `user_uuid`, `uuid`, `GUID`
   all become `data_field:uuid`).
3. Else strip ONE leading `user_|account_|profile_|member_|customer_` prefix and retry the alias lookup.
4. Else try the class regexes; the key is the FULL normalised name (`order_uuid` is `data_field:order_uuid`
   with class `uuid` and is NOT merged into `uuid`).
5. Else `(name, None)`: no node. A bare `id` or `page` never becomes a field. Password-like names create
   no node.

Classes: `uuid`, `user_id`, `account_id`, `email`, `username`, `phone`, `token`, `object_id`
(`python -c "from app.services import graph_ontology as o; print(o.ontology_dict()['field_classes'])"`
lists aliases and regexes). Joins use the data_field node identity only, never the bare class. The raw
spellings go to node metadata `names` (cap 8).

### Derivation and the amber semantics

The `assertion` column carries one of four derivations, never overloaded:

| derivation | meaning | default confidence | cap |
|---|---|---|---|
| structural | membership/navigation (`contains`) | 1.0 | 1.0 |
| observed | read directly from a source record | 0.8 | 0.95 |
| inferred | a join or a guess; carries `rule` and `because` | 0.5 | 0.70 |
| human | asserted through a learning event | 0.95 | 1.0 |

When two builders emit the same key the higher rank wins: human 3 > observed 2 > inferred 1 > structural 0.

UI contract: **dashed amber = inferred** (an unproven join: replay the cited HTTP pair before relying on it),
solid = observed, green solid = human, faint dotted = structural or provenance, struck-through grey =
rejected by a human. A human-confirmed inferred edge renders solid amber with a "confirmed" badge.

### Confidence

- Numeric 0..1, clamped to the derivation cap; the clamp is recorded in `details.confidence_reason`.
- A legacy string `confidence=` argument (the producer's own rating) moves to `details.producer_confidence`
  and no longer becomes the edge confidence (a regex-guessed host mention used to read "high").
- Corroboration is noisy-OR, `1 - prod(1 - c_i)`, over DISTINCT contributions keyed `(extractor or rule id,
  evidence ref)`, recorded in `details.contrib` (cap 20). The same rule on the same evidence changes nothing;
  independent evidence raises confidence, still capped by the derivation. Only semantic families do this;
  structural and provenance edges keep first-wins merging so 100k+ wiki edges stay cheap.
- Only a `confirmed_by_human` review floors confidence at 0.95; that is the one way an inferred edge exceeds 0.70.
  The verdict counts only when the learning event's `actor_type` is `human`; an agent/tool verdict is stored as
  `review_status=agent_reviewed` (stays in the review queue, no confidence change, never "proven").
- `valid_at` of a merged edge is the EARLIEST non-null source time, independent of the order sources are read.
- `details.confidence` keeps a label: >= 0.8 high, >= 0.5 medium, else low.

### Predicate registry

`PREDICATES[name]` declares `family`, `domain`, `range`, `props`, `required`, `multi`, `derivation`, `cap`,
`temporal`, `symmetric`, `lineage` and a sentence `template` (`render_fact`). New typed predicates are
UPPER_SNAKE; legacy wiki predicates keep their lower_snake names so stored ids stay valid.
`canonical_predicate(name)` resolves any case. Families: `structural` and `provenance` are not semantic (never
count as "linked", never walked by chains); `fact`, `epistemic`, `dataflow`, `chain` and `topology` are semantic.
`lineage=false` (chain, topology, SATISFIES) keeps directional facts out of `orphans_to_root` and
`direction=lineage`. `temporal=true` only for new typed predicates; legacy ones are not tombstoned.
Vague predicates (`related_to`, `mentions`, `linked_to`, `associated_with`, `has`, `is`) can never be registered.
No prop may be named with a `SENSITIVE_FIELD` word (pass, token, secret, cookie, session, email, phone, body,
payload, value); a lint test enforces it.

The table below is generated; do not edit it by hand. Regenerate with
`python -m app.services.graph_ontology` (`tests/test_graph_ontology.py::DocsDriftTests` fails when it drifts).

<!-- BEGIN predicate-table (generated by python -m app.services.graph_ontology) -->
| predicate | family | domain -> range | required props | props | derivation |
|---|---|---|---|---|---|
| `contains` | structural | * -> * | - | - | structural |
| `organizes` | structural | collection -> * | - | - | structural |
| `source_node` | structural | relationship -> * | - | - | structural |
| `target_node` | structural | relationship -> * | - | - | structural |
| `supports` | provenance | source_artifact -> * | - | - | observed |
| `produced` | provenance | pipeline_job -> * | - | - | observed |
| `generated` | provenance | pipeline_job -> pipeline_artifact | - | - | observed |
| `mentions_host` | provenance | recon_record -> host | - | - | inferred |
| `documents_host` | provenance | recon_record -> host | - | - | observed |
| `url_host` | provenance | recon_record -> host | - | - | observed |
| `performed` | provenance | actor -> learning_event | - | - | observed |
| `about` | provenance | learning_event -> * | - | - | observed |
| `cites` | provenance | learning_event -> * | - | - | observed |
| `recalled` | provenance | learning_event -> knowledge_source | - | - | observed |
| `reviews` | provenance | learning_event -> relationship | - | - | observed |
| `REFERENCES_CONCEPT` | knowledge | cve,finding,tech,vuln -> knowledge_concept | - | basis | inferred |
| `SUGGESTS_TESTING` | knowledge | data_field,endpoint -> knowledge_concept | - | basis, param | inferred |
| `CLASSIFIED_AS` | knowledge | knowledge_concept -> knowledge_concept | - | kind | human |
| `DOCUMENTED_BY` | knowledge | knowledge_concept -> knowledge_document | - | - | structural |
| `resolves_to` | fact | host -> ip | - | - | observed |
| `cname_to` | fact | host -> host | - | - | observed |
| `runs` | fact | asset,host -> tech | - | - | observed |
| `exposes` | fact | host -> port | - | - | observed |
| `takeover_candidate` | fact | host -> takeover | - | - | inferred |
| `has_lead` | fact | host -> vuln | - | - | observed |
| `serves` | fact | asset,host -> endpoint | - | - | observed |
| `hosts` | fact | host -> js_bundle | - | - | observed |
| `leaks` | fact | js_bundle -> secret | - | - | observed |
| `references` | fact | js_bundle,observation -> cve,endpoint | - | - | observed |
| `identifies` | fact | recon_entry -> * | - | - | observed |
| `recommends` | fact | * -> next_action | - | - | inferred |
| `records_action` | fact | learning_event -> next_action | - | - | observed |
| `has_observation` | fact | host,program -> observation | - | - | observed |
| `affected_by` | fact | asset,endpoint,host,program -> cve,finding | - | - | inferred |
| `suggests` | epistemic | observation -> hypothesis | - | - | observed |
| `targeted_by` | epistemic | asset,endpoint,host,program -> hypothesis | - | - | observed |
| `confirmed_by` | epistemic | hypothesis -> finding | - | - | observed |
| `supported_by` | epistemic | finding,hypothesis,observation -> artifact | - | - | observed |
| `has_session` | epistemic | identity -> auth_session | - | - | observed |
| `uses_webhook` | epistemic | finding -> webhook | - | - | observed |
| `received` | epistemic | webhook -> webhook_callback | - | - | observed |
| `ACCEPTS_PARAM` | dataflow | endpoint -> data_field | param, location | param, location, authenticated | observed |
| `RETURNS_FIELD` | dataflow | endpoint -> data_field | field, path | field, path, status, shape | observed |
| `REQUIRES_PARAM` | dataflow | endpoint -> data_field | param, basis | param, basis | inferred |
| `LEAKS_FIELD_FROM_INPUT` | dataflow | endpoint -> data_field | input, leaks | input, inputs, leaks, response_path, shape, status, auth | observed |
| `SATISFIES_REQUIRED_PARAM` | dataflow | data_field -> endpoint | target, target_param, impact | target, target_param, impact, via_endpoints | inferred |
| `ENABLES_CROSS_HOST_CHAIN` | chain | endpoint -> endpoint | from_host, to_host, via_field | from_host, to_host, via_field, impact | inferred |
| `ENABLES_CHAIN_STEP` | chain | endpoint -> endpoint | host, via_field | host, via_field, impact | inferred |
| `COMPLETES_ATTACK_CHAIN` | chain | endpoint -> outcome | technique, outcome | technique, outcome, via_field, basis | inferred |
| `USES_TECHNIQUE` | epistemic | endpoint,finding,hypothesis -> technique | basis | basis | observed |
| `HAS_IMPACT` | epistemic | finding,hypothesis -> outcome | basis | basis | observed |
| `IMPLEMENTS_WEAKNESS` | epistemic | technique -> technique | - | basis | inferred |
| `RAISES_HYPOTHESIS` | epistemic | cve -> hypothesis | - | basis | inferred |
| `BACKS` | topology | host -> host | role | role, via_fields, endpoints | inferred |
| `SHARES_MECHANISM_WITH` | topology | host -> host | field | field, mechanism | inferred |
| `EVIDENCES` | fact | artifact,webhook_callback -> endpoint,finding | kind | kind, status, occurred_at | observed |
| `EXERCISED` | fact | identity -> endpoint | via | via, vulnerability_class, vulnerability_classes, status | observed |
| `AUTHENTICATES_TO` | fact | identity -> host | basis | basis | observed |
| `CHAINS_WITH` | fact | finding -> finding | - | basis | observed |
| `OBSERVED_ON` | fact | * -> endpoint,host | - | - | inferred |
| `ORIGINATED_FROM` | fact | webhook_callback -> ip | - | - | observed |
<!-- END predicate-table -->

### Quarantine rule

`_Graph.edge` is the single choke point; it calls `validate_edge` (unregistered predicate, domain, range,
missing required prop). Behaviour depends on the path:

- Derived path (adapters and rules): soft-fail. The edge is stored with `details.schema_violation`,
  `review_status = needs_review`, `assertion` forced to `inferred` and confidence at most 0.30. It appears in
  `relationship_review_queue`, is never walked by chains and never counts as linkage. The rebuild result
  reports `schema_violations`.
- Human path (`create_learning_event` with `outcome=corrected`): strict. A `ValueError` names the
  problem and lists the registered predicates. Optional `corrected_props` (flat scalars, at most 200 chars)
  are validated and redacted. An `agent`/`tool` actor is refused (a correction is a durable `human` fact).
- Stored human rows are never downgraded: `replay_human` keeps `assertion=human`, the stored confidence and
  `review_status` for a v4 free-form relation that fails the registry, flags it with `schema_violation`, and
  counts it as linkage. Relation names are canonicalised (`chains_with` -> `CHAINS_WITH`) when matching human
  rows, so a rebuild never mints a second human row for a case variant.
- Extension predicates must be named `x_<ns>_<name>` (`^x_[a-z][a-z0-9_]{2,37}$`) and registered with
  `register_predicate(...)`, domain and range mandatory.

### Edge storage

The unique key is unchanged: `(program_id, source_ref, relation, target_ref)`. Columns added by
`_migration_graph_kg_v5` (all nullable except `props_json`, which defaults to `'{}'`): `valid_at`,
`invalid_at`, `expired_at`, `confidence_score`, `props_json`. `details_json` keeps provenance: derivation,
`review_status`, `evidence_refs`, `extractor` (`adapter:<name>` or `rule:<id>@<version>`), `rule`,
`because` (premise edge ids), `confidence_reason`, `contrib`, `producer_confidence`, `schema_violation`,
`history`. Parallel facts that differ in one prop merge through the registry `multi` map (`input` ->
`inputs`, `vulnerability_class` -> `vulnerability_classes`); two independent stories on one pair are a
documented limitation. The edge id formula is frozen: `rel_` + sha1(program_id + src + rel + dst)[:32];
stored `relationship:<id>` review refs depend on it (a test pins it). Old rows load with NULL new columns
and count as live.

### Bi-temporal rules and the detection-time caveat

Only temporal predicates are invalidated rather than deleted. `valid_at` is world time supplied by the
adapter (pair `Occurred at:`, else `Artifact.uploaded_at`); `invalid_at` / `expired_at` are set when a
rebuild no longer supports the fact. On rebuild: derived rows of live edges are replaced; a live key that
vanished is re-inserted as a tombstone (`invalid_at = expired_at = now`, `invalidated_reason =
source_no_longer_supports`); a tombstoned key that reappears is reinserted live with the old `valid_at` and a
`history` entry; tombstones beyond 5000 per program are pruned oldest first. Cascading invalidation is free:
inferred edges are re-derived from live premises only, so retiring a LEAKS edge retires the SATISFIES,
ENABLES and COMPLETES edges built on it in the same rebuild. Human rows are never deleted or tombstoned.

Caveat: for rebuild-retired edges `invalid_at` is DETECTION time, a proxy for world time. A real world-time
invalidation (a retest says patched) needs RetestRecord ingestion, which is deferred. `graph_needs_rebuild`
cannot see row deletions, so a deleted artifact retires its facts only on the next rebuild triggered by any
other change or `rebuild=true`. Read semantics (`edge_live`): default live; `as_of=T` keeps
`valid_at <= T < invalid_at`; `include_invalid` shows everything.

### Review overlay

`_apply_reviews` reads the latest decisive `relation_review` per `relationship:<id>`, resolves the id to a
prior row (tombstones included) and sets `review_status` / `review_event` / `reviewed_by` on the in-memory
edge; `confirmed_by_human` floors confidence at 0.95, `rejected_by_human` keeps the stored confidence but
removes the edge from premises and chains. Both need a `human` actor_type; agent/tool verdicts become
`agent_reviewed` and change nothing else. Because ids are deterministic, a review survives re-derivation. It
runs after human replay and again after inference (so rule-emitted edges are marked). Limitation: a premise
rejection does not suppress S3 reconnection edges emitted at ingest (only a review of the inferred edge sticks).

### Rebuild order

`rebuild_graph(program, merge_shared=True)` holds a per-program lock (process-local) and runs, in order:

1. ingest adapters in registration order: `files`, `portal`, `http_pairs`, then extensions;
2. `replay_human`, then `_apply_reviews`;
3. inference `graph_infer.RULES` R0..R4 (reviews re-applied after each rule that added edges);
4. `_apply_reviews` again;
5. `link_hosts`, `prioritize`, `orphans_to_root`;
6. persist (carry/retire/reopen temporal edges, tombstone prune; one transaction, one commit) then write
   `recon/GRAPH.generated.*`, the graphify mirror and the shared merge.

Result keys: `root`, `nodes`, `edges` (live only), `merged_into_shared`, `schema_violations`, `invalidated`
(retired this build), `adapter_errors` (`{adapter: error}` for failed non-builtin adapters), `truncated`
(`{rule: items cut by fan-out caps}`), `ingest_stats` (counts of rows skipped on purpose, e.g.
`http_pairs_skipped_host_not_in_graph`). A builtin adapter failure raises before anything is written.

### Inference rules and chains

Rules are plain functions in `graph_infer.RULES`, each emitting only inferred edges with `rule=<id>@<version>`
and `because=[premise ids]`; they skip rejected, quarantined and retired premises. Fan-out caps:
20 leakers and 20 requirers per field, 100 outcome chains; cuts are reported in `truncated`.

- Observed data flow (adapter `http_pairs`, newest 1000 `message/http` artifacts, 256 KB each):
  `ACCEPTS_PARAM`, `RETURNS_FIELD`, `EVIDENCES`, `EXERCISED`, and `LEAKS_FIELD_FROM_INPUT` when a 2xx
  response returns an identifier-class field (uuid, user_id, account_id, email, phone, token) for a different
  identifier-class input (username, email, phone, ids) that is not an echo of any input value. Observed 0.85
  anonymous, 0.70 credentialed (`Authorization`/`Cookie` header name or an `Auth:` trailer). No single-input
  fallback. The claim is only "this response contained that identifier given that input". Values are never
  stored. A pair whose host is not already a host node is skipped (`pair_skipped=host_not_in_graph` on the
  artifact node); unparseable and missing files are counted too.
- R0 `requires_action_request@1`: `ACCEPTS_PARAM` of an identifier-class field on a POST/PUT/PATCH/DELETE
  whose path matches `ACTION_PATH_RE` (recover, reset, forgot, confirm, verify, activate, change-password,
  login, token, otp, 2fa, invite, unlock, delete) becomes `REQUIRES_PARAM {basis: identifier_in_action_request}`
  at 0.50. A pair shows a param was SENT, not that it is mandatory, so requiredness is never claimed higher.
- R0b `requires_attack_path@1`: a hypothesis `attack_path` such as `username -> uuid -> recover/confirm`
  whose last token is a path suffix of a known endpoint and whose previous token is a known field adds
  `REQUIRES_PARAM {basis: hypothesis_attack_path}` at 0.45. R0 + R0b noisy-OR to 0.725, capped to 0.70.
- R1 `leak_satisfies_requirement@1`: for a field with leakers and requirers, `data_field -SATISFIES_REQUIRED_PARAM->
  requirer {target, target_param, impact, via_endpoints}`; confidence `min(0.70, round(min(leak, requires) * 0.9, 2))`.
- R2 `satisfy_enables_step@1`: leaker `-ENABLES_CROSS_HOST_CHAIN->` requirer when hosts differ, else
  `ENABLES_CHAIN_STEP`; same confidence formula.
- R3 `chain_complete_outcome@1`: technique from path + field class (`recovery_identifier_abuse`,
  `idor_id_chaining`, `token_chaining`), outcome from a hypothesis/finding `impact_hypothesis` at 0.60, else the
  technique default at 0.40. No technique and no hypothesis: no COMPLETES edge, the chain stays open
  (`outcome: null`); the system never invents impact.
- R4 `host_topology@1`: `host -BACKS{role: api_backend|data_supplier}-> host` and
  `SHARES_MECHANISM_WITH` (stored once, src < dst, e.g. `user-uuid`) at 0.55.

Chain walker (`graph_infer.find_chains`, query time): DFS over live, non-rejected, non-quarantined `chain`
family edges only, at most 6 ENABLES hops (`max_depth`), 25 out-edges per node, 50 chains. A path ends at an
endpoint with COMPLETES edges (one chain per outcome) or where it cannot extend (open chain). `score =
prod(hop confidences) * severity/10` (severity 5 for an open chain). `proven` is true only when every hop is
observed, human or human-confirmed. Hops expand `because` into premise facts.

Worked example, acme-demo (asserted exactly by `tests/test_graph_infer.py`): assets `api.acme-demo.test` and
`account.acme-demo.test`; pair 1 `GET /v2/profile/lookup?username=alice` returns `{username, uuid,
display_name}`; pair 2 `POST /api/account/recover/confirm` sends `{uuid, code, new_password}` (400);
hypothesis with `attack_path = "username -> uuid -> recover/confirm"`, `impact_hypothesis = "0-Click ATO"`.

| # | edge | confidence |
|---|---|---|
| 1 | lookup `LEAKS_FIELD_FROM_INPUT {input: username, leaks: uuid, response_path: $.uuid, status: 200, auth: none}` -> data_field:uuid | observed 0.85 |
| 2 | confirm `REQUIRES_PARAM {param: uuid}` -> data_field:uuid | inferred 0.70 |
| 3 | data_field:uuid `SATISFIES_REQUIRED_PARAM {impact: bypasses_guessability}` -> confirm | inferred 0.63 |
| 4 | lookup `ENABLES_CROSS_HOST_CHAIN {from_host: api..., to_host: account..., via_field: uuid}` -> confirm | inferred 0.57 |
| 5 | confirm `COMPLETES_ATTACK_CHAIN {technique: recovery_identifier_abuse, outcome: 0-Click ATO}` -> outcome:0-click-ato | inferred 0.60 |
| 6 | host api `BACKS {role: api_backend}` -> host account | inferred 0.55 |
| 7 | host account `SHARES_MECHANISM_WITH {field: uuid, mechanism: user-uuid}` -> host api | inferred 0.55 |

One chain: outcome "0-Click ATO", technique `recovery_identifier_abuse`, cross-host, `proven 0/1`, score
`0.57 * 0.60 * 10/10 = 0.342`. Without the hypothesis the chain still forms but the outcome becomes "Account
Takeover" at 0.40 (`technique_default`); a confirm path `/api/ping` yields no COMPLETES at all.

### Ingest-adapter contract (extensibility seam)

An adapter is `fn(g, program, recon) -> None` registered with `register_adapter(name, fn, builtin=False)`.
It may only call `g.node(ref, kind, key, label, assertion, source, **meta)` and `g.edge(src, predicate, dst,
assertion, evidence, props=..., confidence=..., valid_at=..., rule=..., because=...)`. For a NON-builtin adapter the core enforces the points below in `_Graph.node` / `_Graph.edge` (builtin
adapters are trusted code and skip points 2 and 3's node/evidence checks):

1. Registry only: kinds and predicates are registered or `x_`-namespaced. An unregistered predicate or a domain,
   range or required-prop violation is quarantined (inferred, <= 0.30, needs_review), not dropped; an unregistered
   node kind is refused (the node is not created, `ingest_stats.adapter_nodes_rejected` counts it).
2. Derivation honesty: `observed` only for a fact read from a source record; `inferred` for any join or guess
   (with `because` and `rule`); `structural` for membership; `human` is reserved for the learning-event path
   (any adapter writing `human` is quarantined as `human_reserved`).
3. Provenance: every semantic edge supplies an `evidence` ref and both endpoint nodes already exist, else it is
   quarantined (`missing_evidence`, `missing_node:<ref>`) (`portal:<model>:<id>`, `recon/<path>:<line>`,
   `learning_event:<id>`; a new source documents its prefix, e.g. `skill:<id>`, `memory:<path>#<anchor>`,
   `payload:<id>`). `valid_at` is the source's own timestamp. The runner stamps `details.extractor`.
4. Redaction at the boundary: names, paths, shapes, counts, hashes and pointers only; text goes through
   `_safe_text` / `_safe_record`; no prop named with a `SENSITIVE_FIELD` word.
5. Deterministic and idempotent: identity only through `norm_host`, endpoint templating and `field_key`;
   adapters never write SQL, never compute ids, edge keys or timestamps, and bound their own volume.
6. Failure isolation: a non-builtin adapter that raises is recorded in `adapter_errors[name]` and the rebuild
   continues; a builtin failure propagates.
7. Read-only: adapters may query the DB but never write graph tables.

LLMs never write the graph directly. A human records an edge in the portal correction form (or via
`create_learning_event(..., "human")`): outcome `corrected`, a registered predicate, both nodes existing, an
`evidence_ref` and optional `corrected_props`; this writes a durable `human` row (0.95, `valid_at=now`) that
survives rebuilds. Agents and tools are refused for `corrected`; they record `incorrect`/`inconclusive` with
evidence and the human decides.

Planned adapters (seams only, none built):

| source | would emit |
|---|---|
| `.opencode/skills/*`, `.opencode/rules/chain-table.md` | technique nodes (`attack_id`/`capec_id`), `x_skill_addresses_technique`; the chain table replaces rows of `TECHNIQUES` |
| `memory/` vault notes | `x_memory_note` kind, `x_memory_cites` (hypothesis -> note), evidence ref `memory:<path>#<heading>` |
| payload libraries | `x_payload_family` kind, `x_payload_suits_field_class` so a chain can suggest payloads |
| Arjun / ParamSpider run rows | `ACCEPTS_PARAM` inferred 0.4 with `location` from the row |

### Query modes and token budgets

All additions are optional parameters; existing JSON keys are unchanged.

- `bb_graph_query` (MCP), `GET /api/programs/<id>/graph` and the portal route share modes: `neighbors`
  (default), `chains`, `ontology`. Filters: `predicate` (alias of `relation`, any case, comma list),
  `derivation`, `min_confidence`, `as_of`, `include_invalid`, `typed_only`, `direction=lineage`. An invalid
  `depth`, `limit` or `mode` is HTTP 400. `GET /api/programs/<id>/graph/ontology` returns the registry.
- `mode=chains` takes `from_ref`, `outcome`, `host`, `min_confidence` (compared to the chain SCORE), `max_depth`,
  `limit` and `fmt`. `fmt=compact` (the MCP default) returns only `{count, truncated, text, hint}` with
  `budget_chars=3000` by default (500..8000) and an overflow line `...+N more; narrow with from_ref=/outcome=/min_confidence=`.
  At most 6 lines per chain; `~` marks an inferred hop:

```
CHAIN c_7a1d90e2 score .34 proven 0/1 -> 0-Click ATO (recovery_identifier_abuse) cross-host api.acme-demo.test>account.acme-demo.test
 1 GET api.acme-demo.test/v2/profile/lookup leaks uuid from input username [obs .85]
 2 uuid satisfies required param uuid of POST account.acme-demo.test/api/account/recover/confirm (bypasses_guessability) [~inf .63]
 3 POST account.acme-demo.test/api/account/recover/confirm completes attack chain -> 0-Click ATO [~inf .60]
 NEXT verify hop 2: replay the uuid returned by hop 1 ... record the verdict with bb_graph_record_learning relation_review relationship:<rel_id>
```

- CLI: `bb hunt-graph chains|query|ontology` (`bb graph` is the graphify memory command, a different graph).
- Queues: review, unlinked and contradictions edges gain `fact` and `props`; the unlinked queue gains
  `expected` predicates per node and counts only semantic, non-quarantined edges as linkage.

### UI legend (Portal Graph tab)

Style legend: solid = observed, dashed amber = inferred, green solid = human, faint dotted = structural or
provenance, struck-through grey = rejected. WebGL has no dashes, so inferred edges are hidden in the WebGL
layer and drawn on a 2D overlay (`setLineDash([7, 5])`, width `1.2 + 2 * confidence`; above 2000 inferred
edges they fall back to solid amber). Predicate labels appear only for the hovered neighbourhood, the selected
edge and chain edges. The edge inspector shows the fact sentence, props, derivation chip, confidence and
reason, `valid_at` / `invalid_at`, evidence refs, premises and a "Review this hop" button. Extra filters:
derivation, min confidence, "Typed facts only" and "show history". The "Attack chains" panel lists chains
(outcome, technique, score, cross-host chip, `proven k/n`) and draws the selected chain left to right.

### Deferrals (documented seams)

A `target_episodes` table with content-hash idempotency; LLM extraction, embeddings, FTS5 and communities;
`SAME_AS` entity merge and functional-predicate contradiction detection; a reified AttackChain node and
human-authored nodes; an `as_of` UI; delete-aware freshness; RetestRecord ingestion for world-time
invalidation; a multi-process rebuild lock (today process-local); ownership modelling (does a leaked id belong
to someone else?). The precision of the leak and requirement heuristics on real traffic is unmeasured.
