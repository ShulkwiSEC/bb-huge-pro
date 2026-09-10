# Long-term goal

Ship bb-huge as a fully autonomous, live, end-to-end bug-bounty hunter with a best-in-class operator
console. "Capable" means reliable end-to-end work on a real program — not eloquent responses, not a
single lucky finding, not green synthetic tests alone.

## Required behavior (the system must reliably)
- **Onboard** a real program: fetch + normalize scope/rules/tech, init the portal record and
  `programs/<slug>/` workspace, set the goal-stack files, mark ready.
- **Hunt autonomously** with no per-step human prompting: recon → prioritize (Observation
  `priority`) → hypothesize → test → validate → chain, looping with re-entry for new assets, driven
  by the per-program goal stack and a per-hunt dynamically-assembled system prompt.
- **Delegate correctly:** the lead stays technical owner; specialists return exact commands/
  artifacts/observations + the hypothesis change + next discriminating test; shallow handoffs are
  rejected; failed approaches are recorded and not repeated.
- **Stay in scope and gated:** never touch an asset outside `scope.yaml`; never submit or follow up
  externally without operator approval; never flip `self_registration_allowed` itself.
- **Retrieve, not flood:** recall relevant memory/continuity instead of dumping; checkpoint durable
  progress before compaction/shutdown/retry.
- **Finish the chain:** reproduce from clean state, validate (7-Question + 4 gates), write a
  platform-ready report, snapshot a draft, and either save locally or submit **with operator
  approval**; then preserve reusable memory.
- **Survive interruption:** resume the per-program session after a process restart; recover stale
  claimed work and interrupted sessions idempotently.
- **Show the operator everything, live:** the console streams reasoning, tool calls, tasks,
  evidence, questions, cost/context/rate meters, and the report — at full oh-my-ctf parity + extras.

## Completion gates (the goal is done only when ALL are true)
1. **Autonomy brain:** `Observation.priority`+`rationale` exists (model + migration + API + MCP +
   queue ordering + test); per-program `long-term-goal.md`/`short-term-goals.md` are read and
   advanced; the system prompt is assembled per hunt from program field/techstack. Regression tests
   cover stale-belief reconciliation, wrong execution boundary, context overload, weak delegation,
   repeated approaches, and false blockers.
2. **Autonomous worker:** one resumable SDK session per program drives the MCP portal with scope +
   memory + handoff hooks; start/stop/resume/interrupt work; budget/concurrency/time/rate ceilings
   enforced; session persists and resumes across a process restart. Proven on ≥1 real program.
3. **Durable execution:** agent-session + normalized runtime-event tables exist; activity is ordered
   and replayable by sequence cursor with no duplication on reconnect; cost/token totals are
   accurate; stale claims/sessions recover idempotently.
4. **Console (web) parity + extras:** every feature in [console-spec.md](console-spec.md) parity
   table is present and working (100%), plus the listed bug-bounty extras. Reconnect replays missed
   activity without duplicates; a slow client never blocks the worker.
5. **Console (CLI) parity:** the `bb` CLI console reaches `omc` parity (status / list / start
   (with dry-run) / follow / answer / inspect), with stable `--json` + exit codes, and a
   line-oriented interactive case console.
6. **Report → submit/save:** confirmed findings produce a draft snapshot + platform-specific rewrite
   (HackerOne markdown and bugbounty.sa via `bbsa`); local save works; external submit is
   operator-gated and `bbsa reports push` stays disabled unless `BBSA_ALLOW_PUSH=1` + `--agree`.
7. **Multi-SDK (if wired):** Claude is the reference backend and fully passes. If Codex/OpenCode are
   enabled, each passes live worker + console parity, and the harness sync scripts
   (`sync_codex_harness.py`/`sync_opencode_harness.py`) produce provider copies that pass `--check`.
8. **Evaluation & benchmarking:** the reasoning evaluator runs N repeats per scenario (journaled,
   rate-limit-safe) and passes the behavior rubric; the provider/field workflow matrix runs without
   operator-supplied clues and records the promotion decision. Portal metrics (signal→finding
   conversion, prioritization hit rate, cost per finding) are derivable.
9. **Live end-to-end proof:** on a real in-scope program, the system goes install → hunt → confirmed
   finding → report → (operator-approved submit OR local save), observed live in the console, with a
   preserved evidence trail and memory checkpoint. No scope or gate violation occurred.
10. **Repository health:** full test suite + `compileall` pass; memory index + graph rebuilt and
    retrieval-verified; docs + each subsystem CHANGELOG updated; changes committed on a branch with
    the project trailer.

## Non-goals
- Encoding a specific target's solution, or hard-coding findings into the system.
- Fan-out or bigger context as a substitute for better reasoning.
- Making every SDK backend internally identical.
- New infrastructure (Redis/Celery/Postgres/WebSocket cluster) before a measured limit forces it.
- Claiming any model/provider is universally best from anecdotes — only from the benchmark matrix.

## What "insufficient" looks like
Green unit tests with no live run · one successful program with no repeatability evidence · a console
that renders but drops activity on reconnect · a submit path that isn't operator-gated · a memory
that grows by dumping transcripts. A rate-limit window pauses evidence collection; it never lowers
the standard.
