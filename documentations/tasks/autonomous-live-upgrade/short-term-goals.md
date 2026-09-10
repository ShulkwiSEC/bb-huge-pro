# Short-term goals — the build plan

The ordered execution checklist. Advance the **first incomplete, currently-safe** item; prove each
with output/test/evidence before checking it. Update this file (evidence + next action) after every
item. Phases are ordered by dependency; within a phase, items can parallelize across the architects.

> Legend: `[ ]` todo · `[~]` in progress · `[x]` done (with evidence). Each item names its owner
> agent and its acceptance signal.

## Phase 0 — Autonomy brain foundations
- [x] **Observation `priority`** (`dev-lifecycle-architect`): added `priority` (`hot|warm|cold`,
  default `warm`) + `rationale` to `Observation` (`app/models.py`, `OBSERVATION_PRIORITIES`);
  additive migration `_migration_observation_priority` (`app/migrations.py`); create + PATCH
  validate/persist them (`app/routes/api.py`); triage queue orders `hot>warm>cold` then oldest-first
  (`work_queue_next` `db.case`); exposed via `bb_log_observation`/`bb_update_observation` schemas
  (`mcp_server.py`). **Evidence (offline):** `tests.test_api.V2ApiTests.test_observation_priority_orders_triage_queue`
  passes; full suite 33 passed; `compileall` OK.
- [x] **Goal-stack files** (`dev-lifecycle-architect`): `ensure_program_workspace` scaffolds
  `programs/<slug>/long-term-goal.md` + `short-term-goals.md` (write-if-absent, never clobbered).
  **Evidence (offline):** `tests.test_workspaces.WorkspaceTests.test_goal_stack_files_scaffolded_and_not_clobbered`.
- [x] **Dead-end rule** (`dev-lifecycle-architect`): closing an Observation requires a `rationale`
  (400 otherwise), so the loop can't silently drop signal. **Evidence (offline):**
  `tests.test_api.V2ApiTests.test_closing_observation_requires_rationale`. New-asset **re-entry** is
  worker behavior (assemble a fresh prioritized Observation for new surface) — enforced in Phase 1
  hooks, not a schema rule.

## Phase 1 — Autonomous worker (Claude SDK reference backend)
- [ ] **AgentRuntime + per-program session** (`dev-lifecycle-architect`): one resumable Claude SDK
  session per program, `cwd = programs/<slug>/`, `settingSources:["project","user"]`, the bb-huge
  MCP server passed explicitly, `allowedTools:["mcp__bb-huge__*", …]`, session id stored against the
  program and resumed after restart. **Accept:** start a program, kill the process, resume — context
  restored; the id lives in the portal.
- [ ] **Dynamic system-prompt assembly** (`dev-lifecycle-architect`): build the prompt per hunt from
  field/techstack → role → coordinator + preloaded skills + harness namespace (mirror
  `oh-my-ctf providers/instructions.py`). **Accept:** two programs of different fields get different
  assembled prompts; playbooks load on demand, not inline.
- [ ] **Hooks** (`dev-lifecycle-architect`): `PreToolUse` denies out-of-scope targets (check
  `scope.yaml`), recursive helper delegation, credential leakage, unapproved submission, **destructive
  HTTP verbs/payloads not permitted by policy, and requests over the per-target rate limit /
  per-program request budget** (G1); `Stop` runs the memory checkpoint; `SubagentStop` records the
  handoff. Every outbound target request is **audit-logged** to the runtime-event table. **Accept:** a
  deliberately out-of-scope call AND an over-rate call are both blocked in a test; `Stop` writes a
  checkpoint; the audit log shows method/host/status per request.
- [ ] **Controls + ceilings** (`dev-lifecycle-architect`): start/stop/resume/interrupt; per-program
  `maxBudgetUsd` (with a sane default), concurrency, time, and request-rate ceilings; **a global spend
  ceiling across all workers** + **cost alerts at 50/80/100%** (G4); **a global kill switch** that
  stops all workers (G1). **Accept:** hitting the per-program budget cap ends with the right result
  subtype; the global ceiling blocks a new turn; the kill switch halts all loops + background subagents.

## Phase 2 — Durable execution
- [ ] **Schema** (`dev-lifecycle-architect`): agent-session + normalized runtime-event tables,
  token/cost totals (migrations, additive). **Accept:** events persist; totals reconcile.
- [ ] **Ordered replayable activity** (`dev-lifecycle-architect`): sequence cursor; reconnect via
  `?after=<seq>` replays missed events with **no duplication**; a slow client/webhook never blocks
  the worker. **Accept:** kill+reopen the socket mid-run → no gaps, no dupes.
- [ ] **Idempotent recovery** (`deployment-architect`): recover stale `claimed_by`/`claimed_at` and
  interrupted sessions on startup. **Accept:** a crashed run's claim is reclaimable; no orphan locks.

## Phase 3 — The live web console (headline; see console-spec.md)
- [ ] **Activity stream + transport** (`ux-web-architect`): **SSE** `GET /stream/<program>?after=seq`
  for the server→client activity stream (no new async-server dependency; works under threaded
  waitress) + REST `POST /api/control/*` for steering (decided in plan-review G5), history replay on
  load, auto-reconnect w/ backoff + "replaying missed activity". **Accept:** parity item C1–C4 in
  [console-spec.md](console-spec.md).
- [ ] **Transcript rendering** (`ux-web-architect`): role/agent color coding, badges, collapsible
  tool calls (summarized + full, ANSI-cleaned), every message type in the parity table. **Accept:**
  parity items T*.
- [ ] **Intelligence rail meters** (`ux-web-architect`): context-window meter (%/bar/near/danger/
  compacting), rate-limit meter (plan window/utilization), cost meter (unknown-cost handling), model,
  duration, evidence locker. **Accept:** parity items M*.
- [ ] **Controls + operator chat + quick prompts** (`ux-web-architect`): start/stop/resume/interrupt/
  reset(confirm), operator chat over the channel, quick-prompt buttons, focus/copy-log/clear/jump
  toolbar, verified-result reveal + copy. **Accept:** parity items A*/Q*.
- [ ] **Report panel** (`ux-web-architect`): preview/edit tabs, markdown preview, save, open reader.
  **Accept:** parity items R*.
- [ ] **bb-huge extras** (`ux-lead` + `ux-web-architect`): the extras list in console-spec (pipeline
  board, scope-guard indicator, priority queue view, platform submit panel, dedup hints, multi-
  program switcher, etc.). **Accept:** each extra demoed.

## Phase 4 — The CLI console
- [ ] **`bb` console parity** (`ux-cli-architect`): `bb status`, `bb programs list`, `bb work list
  --program --status`, `bb hunt start --program (--dry-run)`, `bb activity --program --follow`,
  `bb inbox` answer, result inspection — stable `--json` + exit codes, honor `BB_HUGE_URL`/`DEV_KEY`.
  **Accept:** the `omc` five-minute workflow has a `bb` equivalent; JSON schema documented.
- [ ] **Line-oriented interactive console** (`ux-cli-architect`): compose program/case detail + live
  follow + message send in one REPL-style view. **Accept:** watch + steer without the browser.

## Phase 5 — Report → submit / save
- [ ] **Draft snapshot + rewrite** (`report-writer` behavior, wired by `dev-lifecycle-architect`):
  `bb_create_draft` before mutating a confirmed report; platform-specific rewrite for HackerOne
  (markdown) and bugbounty.sa (via `bbsa`, Quill HTML). **Accept:** a confirmed finding yields a
  copy-ready report on each platform + a snapshot.
- [ ] **Submit/save + gating** (`dev-lifecycle-architect`): local save path; operator-gated submit;
  `bbsa reports push` disabled unless `BBSA_ALLOW_PUSH=1` + `--agree`, never persisted; duplicate
  check first. **Accept:** submit is impossible without the gate; save-local works headless.

## Phase 6 — Multi-SDK (optional, if enabling Codex/OpenCode)
- [ ] **Provider adapters** (`dev-lifecycle-architect`): `providers/{codex,opencode}.py` behind the
  shared runtime; session/thread + MCP wiring per sdk-references. **Accept:** live worker parity.
- [ ] **Harness sync scripts** (`dev-lifecycle-architect`): `scripts/sync_{codex,opencode}_harness.py`
  generate `.codex/`/`.opencode/` from canonical `.claude/` with `--check`. **Accept:** `--check` clean.

## Phase 7 — Evaluation & benchmarking
- [ ] **Reasoning evaluator** (`dev-lifecycle-architect`): fixed scenarios, N repeats, journaled,
  rubric-scored (stale beliefs, boundaries, delegation, repeats, blockers, scope). **Accept:** runs
  + report + pass/fail vs baseline. **[design → build]**
- [ ] **Provider/field workflow matrix** + portal metrics. **Accept:** matrix runs clue-free; metrics derivable.

## Phase 8 — Memory upgrade
- [ ] **Cognitive-purpose re-cut** (`dev-lifecycle-architect`): add `patterns`(recognition)/`wiki`
  (semantic)/`heuristics`/`failures`/`observations`/`reasoning` purpose folders; keep domain folders;
  enforce retention discipline via the `Stop` hook. **Accept:** rebuild + retrieval verified; no 2nd root.

## Phase S — Safety, secrets & cost hardening (gates the ship gate; see plan-review.md)
- [ ] **Secrets from env only** (`deployment-architect`): SDK/platform keys never in DB/argv/logs;
  target creds/sessions stay in `Credential`/`AuthSession` (label-scoped), redacted everywhere. **Accept:**
  grep of `mcp_server.log` + audit log shows no secret; a startup check warns on missing keys.
- [ ] **Target-safety envelope** (`dev-lifecycle-architect`): per-target rate limit + per-program
  request budget + destructive-verb denial live in `PreToolUse`; global kill switch works. **Accept:**
  tests for each; kill switch demoed against a running worker.
- [ ] **Audit + cost visibility** (`ux-web-architect`): outbound-request audit log + cost meter +
  alerts surfaced in the console (approval queue X11, scope indicator X3, fleet cost X6). **Accept:** visible live.
- [ ] **Event retention/prune** (`dev-lifecycle-architect`): bounded replay window; older events rolled
  to a compact summary / the `.jsonl` ledger (G6). **Accept:** replay loads a bounded window; DB doesn't grow unbounded.

## Ship gate
- [ ] **Live end-to-end run** on a real in-scope program, observed in the console, ending in an
  operator-approved submit or a local save, with evidence + memory preserved and zero scope/gate
  violations. Then complete [definition-of-done.md](definition-of-done.md).

## Current truth
Plan hardened (see [plan-review.md](plan-review.md): 8 gaps found, resolved at plan level — target
safety envelope, secrets-from-env, SQLite/WAL, global cost ceiling, SSE transport decided, event
retention, offline/live gate split, finding-rate honesty). Implementation started on branch
`feat/autonomous-live-upgrade`.

**Done:** Phase 0 → Observation `priority`+`rationale` (model + migration + API + queue ordering +
MCP schemas + test). Full suite 33 passed, compileall OK. Uncommitted → commit after this checkpoint.

**Next action:** Phase 0 → **goal-stack files on program init** (scaffold
`programs/<slug>/long-term-goal.md` + `short-term-goals.md` from templates), then dead-end/re-entry
rules. Then Phase 1 (autonomous worker) — the largest phase.

**Reality note:** this is a multi-phase build; each phase is landed as a tested slice and checkpointed
here. Offline gates (schema/tests) run per change; live gates (real-program run, reasoning eval) run
at the ship gate and need API keys + an in-scope target.

## Stop conditions
- Rate limit/outage: record next-eligible time; do offline schema/tests/docs; never lower the bar.
- Operator-only blocker: `bb_ask_operator`, record the ID, continue independent work.
- Never mark an item done without its output/test/evidence. Leave the first unchecked item accurate.
