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
