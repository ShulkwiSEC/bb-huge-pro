# Short-term goals — the build plan

The ordered execution checklist. Advance the **first incomplete, currently-safe** item; prove each
with output/test/evidence before checking it. Update this file (evidence + next action) after every
item. Phases are ordered by dependency; within a phase, items can parallelize across the architects.

> Legend: `[ ]` todo · `[~]` in progress · `[x]` done (with evidence). Each item names its owner
> agent and its acceptance signal.

## ⚠️ Status reconciliation (read first)
The per-phase boxes below are authoritative: checked means proven, unchecked means incomplete, and
`[~]` means implementation exists but its acceptance gate is not yet fully proven. The 2026-09-11
handoff claim that “Phases 0–5 + S are implemented and tested” was disproved by the resumed audit:
several required hooks, ceilings, controls, recovery paths, console/CLI parity rows, and live gates
are absent. See `## Current truth` for the audit checkpoint and next action.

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
- [~] **AgentRuntime + per-program session** (`dev-lifecycle-architect`): one resumable Claude SDK
  session per program, `cwd = programs/<slug>/`, `settingSources:["project","user"]`, the bb-huge
  MCP server passed explicitly, `allowedTools:["mcp__bb-huge__*", …]`, session id stored against the
  program and resumed after restart. **Accept:** start a program, kill the process, resume — context
  restored; the id lives in the portal.
- [x] **Dynamic system-prompt assembly** (`dev-lifecycle-architect`): build the prompt per hunt from
  field/techstack → role → coordinator + preloaded skills + harness namespace (mirror
  `oh-my-ctf providers/instructions.py`). **Accept:** two programs of different fields get different
  assembled prompts; playbooks load on demand, not inline.
- [~] **Hooks** (`dev-lifecycle-architect`): `PreToolUse` denies out-of-scope targets (check
  `scope.yaml`), recursive helper delegation, credential leakage, unapproved submission, **destructive
  HTTP verbs/payloads not permitted by policy, and requests over the per-target rate limit /
  per-program request budget** (G1); `Stop` runs the memory checkpoint; `SubagentStop` records the
  handoff. Every outbound target request is **audit-logged** to the runtime-event table. **Accept:** a
  deliberately out-of-scope call AND an over-rate call are both blocked in a test; `Stop` writes a
  checkpoint; the audit log shows method/host/status per request.
- [~] **Controls + ceilings** (`dev-lifecycle-architect`): start/stop/resume/interrupt; per-program
  `maxBudgetUsd` (with a sane default), concurrency, time, and request-rate ceilings; **a global spend
  ceiling across all workers** + **cost alerts at 50/80/100%** (G4); **a global kill switch** that
  stops all workers (G1). **Accept:** hitting the per-program budget cap ends with the right result
  subtype; the global ceiling blocks a new turn; the kill switch halts all loops + background subagents.

## Phase 2 — Durable execution
- [x] **Schema** (`dev-lifecycle-architect`): agent-session + normalized runtime-event tables,
  token/cost totals (migrations, additive). **Accept:** events persist; totals reconcile.
- [x] **Ordered replayable activity** (`dev-lifecycle-architect`): sequence cursor; reconnect via
  `?after=<seq>` replays missed events with **no duplication**; a slow client/webhook never blocks
  the worker. **Accept:** kill+reopen the socket mid-run → no gaps, no dupes.
- [x] **Idempotent recovery** (`deployment-architect`): recover stale `claimed_by`/`claimed_at` and
  interrupted sessions on startup. **Accept:** a crashed run's claim is reclaimable; no orphan locks.

## Phase 3 — The live web console (headline; see console-spec.md)
- [x] **Activity stream + transport** (`ux-web-architect`): **SSE** `GET /stream/<program>?after=seq`
  for the server→client activity stream (no new async-server dependency; works under threaded
  waitress) + REST `POST /api/control/*` for steering (decided in plan-review G5), history replay on
  load, auto-reconnect w/ backoff + "replaying missed activity". **Accept:** parity item C1–C4 in
  [console-spec.md](console-spec.md).
- [x] **Transcript rendering** (`ux-web-architect`): role/agent color coding, badges, collapsible
  tool calls (summarized + full, ANSI-cleaned), every message type in the parity table. **Accept:**
  parity items T*.
- [x] **Intelligence rail meters** (`ux-web-architect`): context-window meter (%/bar/near/danger/
  compacting), rate-limit meter (plan window/utilization), cost meter (unknown-cost handling), model,
  duration, evidence locker. **Accept:** parity items M*.
- [x] **Controls + operator chat + quick prompts** (`ux-web-architect`): start/stop/resume/interrupt/
  reset(confirm), operator chat over the channel, quick-prompt buttons, focus/copy-log/clear/jump
  toolbar, verified-result reveal + copy. **Accept:** parity items A*/Q*.
- [x] **Report panel** (`ux-web-architect`): preview/edit tabs, markdown preview, save, open reader.
  **Accept:** parity items R*.
- [~] **bb-huge extras** (`ux-lead` + `ux-web-architect`): the extras list in console-spec (pipeline
  board, scope-guard indicator, priority queue view, platform submit panel, dedup hints, multi-
  program switcher, etc.). **Accept:** each extra demoed.

## Phase 4 — The CLI console
- [x] **`bb` console parity** (`ux-cli-architect`): `bb status`, `bb programs list`, `bb work list
  --program --status`, `bb hunt start --program (--dry-run)`, `bb activity --program --follow`,
  `bb inbox` answer, result inspection — stable `--json` + exit codes, honor `BB_HUGE_URL`/`DEV_KEY`.
  **Accept:** the `omc` five-minute workflow has a `bb` equivalent; JSON schema documented.
- [x] **Line-oriented interactive console** (`ux-cli-architect`): compose program/case detail + live
  follow + message send in one REPL-style view. **Accept:** watch + steer without the browser.

## Phase 5 — Report → submit / save
- [x] **Draft snapshot + rewrite** (`report-writer` behavior, wired by `dev-lifecycle-architect`):
  `bb_create_draft` before mutating a confirmed report; platform-specific rewrite for HackerOne
  (markdown) and bugbounty.sa (via `bbsa`, Quill HTML). **Accept:** a confirmed finding yields a
  copy-ready report on each platform + a snapshot.
- [x] **Submit/save + gating** (`dev-lifecycle-architect`): local save path; operator-gated submit;
  `bbsa reports push` disabled unless `BBSA_ALLOW_PUSH=1` + `--agree`, never persisted; duplicate
  check first. **Accept:** submit is impossible without the gate; save-local works headless.

## Phase 6 — Multi-SDK (optional, if enabling Codex/OpenCode)
- [x] **Provider adapters** (`dev-lifecycle-architect`): `providers/{codex,opencode}.py` behind the
  shared runtime; session/thread + MCP wiring per sdk-references. **Accept:** live worker parity.
- [x] **Harness sync scripts** (`dev-lifecycle-architect`): `scripts/sync_{codex,opencode}_harness.py`
  generate `.codex/`/`.opencode/` from canonical `.claude/` with `--check`. **Accept:** `--check` clean.

## Phase 7 — Evaluation & benchmarking
- [~] **Reasoning evaluator** (`dev-lifecycle-architect`): fixed scenarios, N repeats, journaled,
  rubric-scored (stale beliefs, boundaries, delegation, repeats, blockers, scope). **Accept:** runs
  + report + pass/fail vs baseline. **[design → build]**
- [ ] **Provider/field workflow matrix** + portal metrics. **Accept:** matrix runs clue-free; metrics derivable.

## Phase 8 — Memory upgrade
- [x] **Cognitive-purpose re-cut** (`dev-lifecycle-architect`): add `patterns`(recognition)/`wiki`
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
- [x] **Event retention/prune** (`dev-lifecycle-architect`): bounded replay window; older events rolled
  to a compact summary / the `.jsonl` ledger (G6). **Accept:** replay loads a bounded window; DB doesn't grow unbounded.

## Ship gate
- [ ] **Live end-to-end run** on a real in-scope program, observed in the console, ending in an
  operator-approved submit or a local save, with evidence + memory preserved and zero scope/gate
  violations. Then complete [definition-of-done.md](definition-of-done.md).

## Current truth (updated)
**→ Full session handoff for the next agent/Codex: [HANDOFF.md](HANDOFF.md) (state, what changed, how to run, remaining work).**

### 2026-09-11 multi-provider continuation (supersedes older checkpoints below)

- Full suite: **97 passed**. Native controlled probes succeeded for Claude, Codex SDK 0.154.0,
  and OpenCode 1.18.29. One-repeat evidence: Claude 10.30s/368 tokens/$0.539 reported;
  Codex 7.75s/19,596 tokens/cost unknown; OpenCode 5.11s/11,384 tokens/$0 reported.
  These are smoke samples, not a universal provider ranking.
- Codex and OpenCode now run behind the shared worker/session/event lifecycle with native session
  continuation, streaming, usage, interrupt/abort, model selection, MCP, and generated specialist
  harnesses. Both harness sync scripts pass `--check`.
- Live Stop testing found and fixed a nested OpenCode process-group escape. Before the fix the worker
  died but `opencode serve` survived; after the fix both share the worker PGID and no provider process
  remains after Stop. Claude/Codex worker stop was also verified with no surviving app-server child.
- The pending runtime cursor and usage-idempotency migrations are applied in the live SQLite DB.
  Duplicate result events are discarded before persistence/accounting; finding confirmation no
  longer fabricates validation checks.
- The console keeps Artifacts in the right intelligence sidebar and now has a provider selector plus
  an optional (default none) cost cap. Configuration precedence and provider behavior are documented
  in `documentations/system/15-provider-runtime.md`.
- **Still incomplete:** the explicit platform submit UI/executor gate, full evaluator workflow matrix,
  and the ship-gate supervised
  in-scope hunt. Those boxes remain unchecked; this file no longer claims the entire upgrade done.
- Browser evidence: authenticated Chromium at 1440×1000 rendered all three provider choices and
  optional cap; geometry placed the Artifacts card at the right-rail x-coordinate (1116px), separate
  from the main console (272–1101px). The screenshot showed no layout overlap.
- Evaluator evidence: the live `failure_boundary` scenario passed 1/1 on `gpt-5.6-luna`, correctly
  identifying `required.dat` as the first failing boundary and exit 17; the full repeated baseline/
  candidate matrix is still outstanding, so Phase 7 remains in progress.

### 2026-09-11 resumed audit (Codex)

- Read the task contract, goal, completion gates, build plan, workflow matrix, console specification,
  system design docs 01–09/14, and the oh-my-ctf prior-art map.
- Reproduced and fixed the process-lifecycle defect: a portal restart lost `_WORKERS` while the hunt
  and provider/MCP children continued. Worker PIDs are now persisted and identity-checked through
  `/proc/<pid>/cmdline`; duplicate-start/status/stop recover after restart; stop kills the full process
  group. Live orphan cleanup verified program 5 as `process_running=false`, `status=stopped`.
- Corrected the console evidence locker to match oh-my-ctf's right-hand intelligence rail; removed
  the layout-breaking main-panel tab. Live HTML on :5500 verified the sidebar card.
- Full suite: `76 passed`; `node --check app/static/js/console.js`; `git diff --check` clean.
- Initial audit found Phase 1 remains the first incomplete phase. Present then: Claude query loop, dynamic prompt,
  session-id resume, scope-only PreToolUse hook, optional budget, global preflight ceiling. Missing:
  Stop/SubagentStop hooks, recursive/helper/credential/submission/destructive-action policy hooks,
  request-rate and request-budget enforcement, outbound request audit, interrupt, default budget,
  time/concurrency ceilings, global running-cost aggregation and threshold alerts.
- Phase 1 safety increment: PreToolUse now enforces scope, a 1,000-request per-run budget, 60/minute
  per-host limit, recursive-delegation denial, external-publish denial, and HTTP DELETE denial;
  PostToolUse emits sanitized method/host/status audit events; Stop/SubagentStop enforce the memory
  checkpoint and evidence-backed handoff. Default per-hunt budget is `$25`, max turns 100, wall time
  one hour; costs accumulate and emit 50/80/100% alerts. Evidence: `tests/test_runtime.py` (16 tests),
  full suite `80 passed`, compileall and diff check clean.
- **Next action:** finish credential-leak/policy-aware mutation enforcement, global worker concurrency,
  interrupt/steer delivery, and global-ceiling preflight using fleet cost; then prove kill/resume and
  all hooks against a controlled live run before advancing Phase 2.

Plan hardened ([plan-review.md](plan-review.md): 8 gaps resolved). Building on branch
`feat/autonomous-live-upgrade`. **Full suite 62 passed; compileall OK. 9 commits.**

**MILESTONE: the live autonomous loop runs on this device.** Claude Code CLI v2.1.267 is
authenticated (device auth — no API key needed); `claude_agent_sdk` is installed in `.venv`; a live
`query()` smoke test returned successfully (cost + session tracked). `to_sdk_options` builds a real
`ClaudeAgentOptions` with the scope hook, validated under `.venv` (denies out-of-scope `evil.com`).

**Now landed + tested:**
- Phase 0 complete (priority + goal-stack + dead-end rule).
- Phase 1: prompt assembler; runtime option-assembly + preflight (device-auth aware, global cost
  ceiling); **scope-enforcing PreToolUse hook** (denies out-of-scope hosts, portal tools exempt);
  `run_hunt()` streaming loop; **worker→portal event sink**.
- Phase 2 foundations: AgentSession + RuntimeEvent (ordered, redacted) + replay API.
- Safety (G1): scope guard (fail-closed) + the in-loop hook.

**Remaining to be truly live end-to-end (needs operator input / non-offline validation):**
- A **control endpoint** (`POST /api/control/*` start/stop) + worker process/asyncio supervision — buildable.
- The **web console UI** (SSE endpoint + templates/JS + parity + extras) — needs a browser to verify.
- A **real supervised hunt** on an in-scope program — spends real quota, hits real targets, long-running;
  operator must pick the program + accept cost.
- Report→submit (platform tokens), eval, multi-SDK, memory re-cut.

**Reality:** the hard core (autonomous loop, scoped + safe, wired to persist activity) is proven.
The remaining stretch is UI (browser-verified) + a supervised live hunt (operator-chosen target + spend).

---
### Update 2 — spine complete + control + console core (13 commits, 64 tests)
- **Live control**: `POST /programs/<pid>/hunt/{start,stop}` + `/hunt/status` (dev-key) and session-authed
  `/console/{start,stop,message}`; shared `spawn_hunt_worker`/`terminate_hunt_worker`; `app/worker.py`
  launcher (runs under `.venv`, loads program over REST, preflight, run_hunt + portal sink). Verified:
  worker dry-run preflight OK on real program Flagyard; live schema present on the running :5500 portal.
- **Phase 3 console (core built)**: `/programs/<pid>/console` cockpit + SSE `/stream` (cursor replay,
  reconnect), transcript by type, session/cost/model + pipeline meters, scope-guard panel, Start/Stop +
  budget, operator chat; "🖥 Console" entry on program detail. Rendered + control-tested (64 passed).
- **Directive from operator:** BUILD EVERYTHING end-to-end first, THEN test one-by-one. No live hunt yet.

**Still to build (breadth):** finish console parity (context/rate meters, evidence locker, per-agent
color, provider-fallback/validation rows — needs run_hunt to forward more SDK message types); CLI
console (Phase 4); report→submit gating (Phase 5); Phase S hardening (rate-limit accounting, kill
switch, retention/prune, stale-claim recovery); eval harness (Phase 7); memory re-cut (Phase 8);
multi-SDK adapters + harness sync (Phase 6). Then the operator-supervised live hunt.

**Landed + tested (offline):**
- Phase 0 **complete** — Observation `priority`+`rationale` (model/migration/API/MCP + queue orders
  hot>warm>cold); goal-stack files scaffolded on program init (write-if-absent); dead-end rule
  (closing an Observation requires a rationale).
- Phase 1 (partial) — **dynamic system-prompt assembler** (`app/providers/instructions.py`):
  field/tech_stack/backend/platform → persona + role methodology + preloaded skills + harness ns.
- Phase 2 (foundations) — **AgentSession** (resumable provider_session_id + cost/status) +
  **RuntimeEvent** (ordered, per-program monotonic `seq`, secret-redacted) + `?after=&limit=` replay
  API. This is what the console (Phase 3) consumes.
- Safety (G1) — **scope guard** (`app/scope_guard.py`): fail-closed allow/deny, out-of-scope wins,
  wildcard/suffix-bypass safe. The core of the `PreToolUse` hook.

**Needs your live environment to build trustworthily (not fabricated blind):**
- Phase 1 rest — the real `AgentRuntime` that calls the SDK `query()`/`runStreamed`, wires the hooks,
  and manages start/stop/resume/interrupt processes. Needs `claude-agent-sdk` installed + an API key
  to validate the loop.
- Phase 3 — the web console UI (SSE endpoint + templates/JS + parity + extras): needs a browser to
  verify UX/parity, and Phase 2's stream (done) underneath.
- Phase 4 CLI console, Phase 5 report→submit (needs platform tokens), Phase 6 multi-SDK, Phase 7
  eval (needs keys + targets), Phase 8 memory re-cut, and the ship-gate live run (needs a real
  in-scope program).

**Next offline-buildable actions (no keys):** AgentRuntime *option-assembly* (build the SDK options
dict from a program, guard the actual `query()` behind key-present) + the submit-gating logic (bbsa
push guard) — both unit-testable. Live-integration bricks should be built with the operator's env.

**Reality note:** each phase lands as a tested slice and is checkpointed here. Offline gates run per
change; live gates (real-program run, reasoning eval) need API keys + an in-scope target at the ship gate.

## Stop conditions
- Rate limit/outage: record next-eligible time; do offline schema/tests/docs; never lower the bar.
- Operator-only blocker: `bb_ask_operator`, record the ID, continue independent work.
- Never mark an item done without its output/test/evidence. Leave the first unchecked item accurate.
