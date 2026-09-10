# Plan review — gaps, weaknesses, resolutions

Reviewed the whole plan folder + the design it references before implementation. Each gap below is
**resolved at the plan level** here (and the affected plan files patched). Ordered by severity.

## G1 — Autonomous offensive tooling has no target-safety envelope (CRITICAL)
**Gap:** the scope-guard hook checks *which* asset, but nothing bounds *how hard* the autonomous
worker hits a live target (request rate, concurrency, destructive verbs), and there's no per-request
audit trail or kill switch. A runaway autonomous hunter against a real program is a legal + relationship risk.
**Resolution (new Phase S, before the ship gate; hooks land in Phase 1):**
- `PreToolUse` also enforces a **per-target rate limit** and **per-program request budget**, and
  **denies destructive HTTP verbs / payloads** not permitted by policy.
- **Audit log:** every outbound request the worker makes against a target is appended to the
  runtime-event table (method, host, status, timestamp) — reviewable in the console (extra X3/X11).
- **Global kill switch:** one control that stops all program workers immediately.
- Honor the recon rule already in memory: bounded scans, one pass, no rate-escalating reruns.

## G2 — Secrets management is unspecified (CRITICAL)
**Gap:** the system needs SDK provider API keys, platform tokens (`bbsa`, HackerOne), and target
credentials. The plan never says where they live; the identity subsystem already flags a plaintext caveat.
**Resolution:** SDK/platform keys come from **environment only** (never DB, never committed, never in
argv/logs). Target credentials/sessions stay in the existing `Credential`/`AuthSession` tables under
their label; document the plaintext-at-rest caveat and keep them redacted from all JSON/logs/console.
Add a plan item to confirm no secret is logged (grep the audit log + `mcp_server.log`).

## G3 — SQLite under many concurrent workers + long-lived streams (HIGH)
**Gap:** bb-huge is a single SQLite DB; the plan adds N per-program workers writing events + long-lived
console streams. Contention/locking risk.
**Resolution (locked decisions, added to reference.md):**
- Keep **WAL mode + short-lived connections** (oh-my-ctf's pattern); writes are small and serialized.
- The activity stream reads from the DB, not a second store; **one writer path** (the runtime-event
  append) per worker.
- Bump waitress `threads` to cover concurrent streams + API; document a per-host **concurrent-console
  connection budget**. Move to Postgres only if a measured lock-contention limit is hit (ponytail).

## G4 — Cost runaway across programs (HIGH)
**Gap:** `maxBudgetUsd` is per-program; nothing caps total spend across all running workers, and there's
no default.
**Resolution:** add a **global spend ceiling** (env-configured) checked before any worker starts a turn;
a sane **default per-program budget** so a misconfigured run can't burn unbounded; **cost alerts**
(notify + console meter) at 50/80/100%. Surfaced in the fleet view (X6).

## G5 — Console transport was left open (MEDIUM — decide now)
**Gap:** "WS or SSE" undecided; bb-huge's deps are tiny (no async server), waitress is threaded.
**Resolution (locked):** **SSE** for the live activity stream (one-way server→client, no new heavy
dependency, works under threaded waitress) + **existing/new REST `POST /api/control/*`** for steering
(start/stop/resume/interrupt/message), mirroring oh-my-ctf's `control.py`. This gives full parity
(the oh-my-ctf console is effectively server-push stream + POST controls) without adding a WebSocket
async stack. Revisit WebSocket only if a measured need for true low-latency bidi push appears. The
`?after=<seq>` cursor + reconnect/replay works identically over SSE.

## G6 — Runtime-event table grows unbounded (MEDIUM)
**Gap:** every tool call becomes a row; long hunts bloat the DB and slow replay.
**Resolution:** add a **retention/prune policy** (keep full detail for the active/recent window; roll
older events to a compact summary or the `.bb-hunt-progress.jsonl` ledger). Replay loads a bounded
window by default. Added to Phase 2.

## G7 — Live-only vs offline-testable gates weren't separated (MEDIUM)
**Gap:** completion gates mix things CI can run (schema/tests) with things needing API keys + real
targets (live run, reasoning eval). Risk of "can't test → skip".
**Resolution:** the `definition-of-done.md` evidence for each box states whether it's **offline**
(unit/integration test, no keys) or **live** (needs keys/targets). Offline gates run in CI every
change; live gates run against a real program at the ship gate. Nothing marked done without its
matching evidence type. (No file change needed — this is the convention; noted here.)

## G8 — Finding-rate expectation is not a software guarantee (HONESTY)
**Gap:** "worth $100k / 3 criticals a week" is an outcome, not something code can guarantee — yield
depends on the programs/targets in scope, their maturity, and disclosure timing.
**Resolution:** the plan builds the **capability + safety rails + measurement** that maximize the odds
and make yield *observable* (the eval matrix + portal metrics: signal→finding conversion, cost per
finding). Outcome claims are reported as **measured metrics**, never asserted. Added as a note to
`Goal.md`. This does not lower the engineering bar — it keeps claims honest.

## Non-gaps (checked, fine as-is)
- `Program.field` (default `web`) and `tech_stack` already exist → the dynamic-prompt inputs are ready.
- The work queue (`_WORK_QUEUE_MODELS` / `work_queue_next`) already exists → Phase 0 only adds
  priority ordering to it, not a new queue.
- Migrations are additive with an `_add_column_if_missing` helper → Phase 0 migration fits the pattern.
- One doc/memory root already enforced.

## Applied plan patches
- `short-term-goals.md`: added **Phase S — Safety, secrets & cost hardening** and folded G1/G2/G4
  hook items into Phase 1; noted the SSE decision in Phase 3.
- `reference.md`: added locked decisions for transport (SSE+REST), SQLite/WAL/threads, global budget,
  secrets-from-env, event retention.
- `Goal.md`: added the finding-rate honesty note.
- `definition-of-done.md`: convention that each box's evidence is tagged offline vs live (G7).
