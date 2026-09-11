# HANDOFF — autonomous-live-upgrade (for the next session / Codex)

> **2026-09-11 Codex audit correction:** the TL;DR below overstates completion and its process IDs,
> test count, and remaining-work summary are stale. The resumed audit implemented durable Stop,
> console/CLI gaps, recovery, truthful validation events, usage idempotency, report preparation,
> metrics, memory folders, and first-class Claude/Codex/OpenCode runtimes. Current evidence is
> **96 passing tests**, native smoke runs for all three providers, clean harness sync checks, and a
> live OpenCode worker-stop test that leaves no server child. The authoritative remaining work is
> the unchecked list in `short-term-goals.md`: browser acceptance, retention/pruning, explicit
> submit UI/executor gating, the full workflow evaluator, and the supervised in-scope ship gate.
> Provider architecture is documented in `documentations/system/15-provider-runtime.md`.

Written 2026-09-11 by the Claude session on branch **`feat/autonomous-live-upgrade`**. Read this to
review what changed and continue from here. Companion files in this folder: `Goal.md`,
`long-term-goal.md`, `short-term-goals.md` (live checklist), `plan-review.md`, `console-spec.md`,
`workflow-matrix.md`, `definition-of-done.md`, `reference.md`.

## TL;DR
The autonomous bug-bounty system is **built and operable end-to-end**, and the live loop is
**proven on-device**: a real hunt ran against `*.flagyard.com`, did in-scope recon (HTTP 200,
found UUID object IDs, 401 auth enforcement), stayed in scope, and raised an operator Inbox
question on the auth wall. 23 commits, **76 tests**, all green. Not every breadth phase is finished
(see "Remaining"). No production performance ("3 criticals/week") has been measured — that needs
real hunts over time.

## How to review this work
```bash
git checkout feat/autonomous-live-upgrade
git log --oneline main..HEAD          # 23 commits (list below)
git diff --stat main..HEAD            # 64 files, +5864/-21
python -m unittest discover -s tests  # 76 tests, expect OK
python -m compileall -q app mcp_server.py
```
Design lives in `documentations/system/` (01–14) and `documentations/sdk-references/` (incl.
`oh-my-ctf-prior-art.md`). Prior art: `/data/Work/oh-my-ctf`.

## Operational state RIGHT NOW (important)
- **The portal runs on the HOST, not Docker.** `python run.py` under `.venv` on **:5500** (PID was
  282091 — re-check with `ss -ltnp 'sport = :5500'`). Restart: `set -a; . ./.env; set +a; .venv/bin/python run.py`.
- **Why host, not Docker:** device auth (Claude Code CLI) + `claude_agent_sdk` (in `.venv`) + the
  recon toolkit live on the host. The Docker container had none of these, so portal-spawned workers
  died at preflight → "Hunt started but nothing happens". Docker container is **stopped** (not
  removed): `docker start bb-huge` to revert (but then the DB diverges — see below).
- **DB:** migrated from the Docker volume to `instance/bb_huge.db` (has the 17 real programs + new
  schema). Backups: `instance/bb_huge.db.dockersnapshot-*` and `.hostbak-*`.
- **Auth:** device auth (no API key). `.venv/bin/python -c "from app.providers import auth_available; print(auth_available())"` → True.
- **Env:** `.env` has `DEV_KEY`, `FLASK_PORT=5500`, `BB_HUGE_URL=http://127.0.0.1:5500`. Workers need these + `PROGRAMS_ROOT`.

## How to run a hunt
- **Web console:** `/programs/<id>/console` (session login with DEV_KEY) → Start / Stop / chat.
- **CLI:** `bb programs`, `bb hunt <id> [--budget N]`, `bb hunt-status <id>`, `bb activity <id> --follow`.
- **Worker directly (supervised):** `.venv/bin/python -m app.worker <id> [--budget N] [--dry-run] [--prompt "..."]`
  (env: `BB_HUGE_URL=:5500`, `DEV_KEY`, `PROGRAMS_ROOT=$PWD/programs`).

## New architecture (what to read in the code)
| Concern | File |
|---|---|
| Per-hunt prompt assembly (field→persona+skills+harness) | `app/providers/instructions.py` |
| Runtime: options, preflight, scope hook, `run_hunt`, event sink | `app/providers/runtime.py` |
| Worker launcher (loads program, preflight, runs, persists) | `app/worker.py` |
| Scope guard (fail-closed allow/deny; the PreToolUse core) | `app/scope_guard.py` |
| Submit/save gate (fail-closed, operator-gated) | `app/submit_guard.py` |
| Hunt control + Phase-S ops (kill-switch/recover/prune) | `app/routes/api.py` (end of file) |
| Web console (SSE stream + control + message) | `app/routes/console.py`, `templates/console.html`, `static/js/console.js` |
| Models: `AgentSession`, `RuntimeEvent` (+ `Observation.priority/rationale`) | `app/models.py` |
| Migrations for the above | `app/migrations.py` (`_migration_observation_priority`, `_migration_runtime`) |
| Tests | `tests/test_{api,ops,runtime,scope_guard,submit_guard,providers,workspaces}.py` |

Data flow: worker (`run_hunt`) → SDK `query()` with the scope-guard `PreToolUse` hook → messages
forwarded via `make_portal_sink` → `POST /programs/<id>/events` (ordered `seq`, secret-redacted) →
console SSE `/programs/<id>/stream?after=<seq>` renders them.

## Commits on this branch (newest first)
```
4da2a50 console: integrate UI polish + LLMOps meters
cdd90ff console: thinking/rate-limit as meters, not transcript spam
5a5a890 llmops: drop cost cap; prompt caching; filter system-event spam
74789fe fix(console): 500 once events exist (RuntimeEvent not subscriptable)
8694a63 fix(scope-guard): parse real-world bulleted-wildcard scope format
78d510d fix: make hunts actually run — host execution + visible failures + SSE fix
5ad8376 Phase S — kill switch, stale-claim recovery, event retention
298bb4e Phase 5 — submit/save guard
7fba6eb Phase 4 — CLI console
e1e8a97 Phase 3 — live web console (SSE + cockpit)
593afdd hunt control endpoints + worker launcher
bbc4620 worker→portal event sink
dda94b3 Phase 1 — live run wiring + scope-enforcing PreToolUse hook
c2308ed Phase 1 — AgentRuntime option-assembly + preflight
3a6275f scope guard — fail-closed allow/deny
7e2f268 Phase 2 — agent session + ordered activity log
070c720 Phase 1 — dynamic system-prompt assembler
39cdb5e Phase 0 complete — goal-stack scaffolding + dead-end rule
a36387e Phase 0 — Observation priority + full plan & system docs
(+ 4 doc-checkpoint commits)
```

## Done vs remaining (against short-term-goals.md)
**Done + tested:** Phase 0 (priority/goal-stack/dead-end), Phase 1 (prompt assembler, runtime,
scope hook, run loop, event sink, worker), Phase 2 (agent-session + ordered activity + replay),
Phase 3 (web console core + UI polish), Phase 4 (CLI console), Phase 5 (submit gate + `POST /findings/<fid>/prepare-submission`: draft snapshot + fail-closed gate), Phase S
(kill-switch/recover/prune), plus **LLMOps** (no cost cap; prompt caching via
`exclude_dynamic_sections`; native compaction; event filtering; token/rate meters; **configurable model** via `app.worker --model` / options for cost tuning).

**Remaining (for you to continue):**
1. **Authenticated hunt** — the agent hit Flagyard's auth wall; the operator answered the Inbox
   blocker `ac36e06c…` with a **live Bearer token for `api.flagyard.com`** (SECRET — it's in the
   inbox answer; treat as a credential, don't log it). Next: run an authenticated hunt to test
   BOLA/authz on the **UUID object IDs** already found. The worker resumes the answered inbox +
   session automatically; confirm it consumes the token via the identity/session subsystem rather
   than raw-pasting it.
2. **Full console parity** vs `console-spec.md` — evidence locker is wired; still want the pipeline
   board, priority-queue view, per-agent color, provider-fallback/validation rows, approval queue.
3. **Eval + benchmarks (Phase 7)** — `scripts/` was copied from oh-my-ctf (`benchmark_providers.py`,
   `evaluate_solver_*.py`); wire/adapt them to bb-huge, or build the reasoning evaluator per doc 13.
4. **Memory cognitive re-cut (Phase 8)** and **multi-SDK harness (Phase 6)** — `.codex/` exists
   (mirrored harness); needs the `scripts/sync_*_harness.py` + provider adapters.

## Known issues / caveats
- `.codex/` and `scripts/` are **untracked** (operator copied `scripts/` from oh-my-ctf; `.codex/`
  is a mirrored harness). Not committed — decide whether to wire + commit them.
- The scope hook's Bash host-extraction is URL-regex only (`candidate_targets`) — a `ponytail:`
  known ceiling; upgrade to arg parsing if needed. It already correctly denied `sso.tuwaiq.edu.sa`.
- Budget is **optional/off by default** now (operator guardrail only). If you want a hard ceiling,
  set `BB_HUGE_GLOBAL_SPEND_CEILING_USD` (env) or pass `--budget`.
- The worker registry (`_WORKERS`) is in-process; a portal restart forgets running workers (they
  keep running as detached processes; `hunt/status` won't track them). Fine for now.
- Honesty: "$100k / 3 criticals a week" is a production outcome, reported as **measured metrics**
  (signal→finding conversion, cost/finding), never guaranteed by the software.

## Definition of done
See `definition-of-done.md`. The offline gates pass; the live gate has been partially met (real
in-scope hunt validated; authenticated BOLA hunt + measured findings remain).
