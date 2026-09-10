# Definition of Done — final checklist

The upgrade is **done** only when every box below is checked with real evidence (a command output, a
test result, a live-run artifact, a console screenshot/recording). This mirrors the completion gates
in [long-term-goal.md](long-term-goal.md) as a single actionable checklist. Passing unit tests alone
is **not** done; one successful run is **not** done.

> Convention: `[ ]` unchecked · `[x]` checked, followed by `— evidence:` and the proof
> (command + result, test name, file path, or recording). No box is checked without its evidence.

## 1. Autonomy brain
- [ ] `Observation.priority` (`hot|warm|cold`) + `rationale`: model + migration + API + MCP + queue
  ordering. — evidence: migration runs on an existing DB; test proves `hot` dequeues before `warm`.
- [ ] Per-program goal-stack files created on onboarding and read/advanced by the worker. — evidence.
- [ ] Per-hunt dynamic system-prompt assembly (field/techstack → role + skills + harness). — evidence:
  two fields → two prompts.
- [ ] Reasoning regressions cover: stale-belief reconciliation, wrong execution boundary, context
  overload, weak delegation, repeated approaches, false blockers. — evidence: tests green.

## 2. Autonomous worker
- [ ] One resumable SDK session per program driving the MCP portal; session id persisted. — evidence.
- [ ] Scope-guard `PreToolUse` hook blocks out-of-scope targets + unapproved submission. — evidence:
  a deliberate out-of-scope call is denied in a test.
- [ ] `Stop`/`SubagentStop` hooks run the memory checkpoint + record handoffs. — evidence.
- [ ] start / stop / resume / interrupt work; budget/concurrency/time/rate ceilings enforced. — evidence:
  budget cap ends with the correct result subtype.
- [ ] Resume after a process restart restores context (not a fresh start). — evidence.

## 3. Durable execution
- [ ] agent-session + normalized runtime-event tables + token/cost totals. — evidence.
- [ ] Activity ordered + replayable by sequence cursor; reconnect replays missed with **no dupes**;
  slow client never blocks the worker. — evidence: forced reconnect mid-run shows no gaps/dupes.
- [ ] Stale claims/sessions recover idempotently on startup. — evidence.

## 4. Console — web (100% parity + extras)
- [ ] **Every parity row in [console-spec.md](console-spec.md) (C/T/M/A/Q/R) is `[x]`.** — evidence:
  the mandatory side-by-side vs `oh-my-ctf/web/static/chat.js` + `challenge.html`, recorded in
  `short-term-goals.md`.
- [ ] Extras X1–X12 each demoed (pipeline board, priority view, scope-guard indicator, submit panel,
  identity panel, multi-program switcher, goal-stack panel, severity/reward, bounty quick prompts,
  HTTP-pair viewer, approval queue, a11y/dark/keyboard). — evidence.
- [ ] Renders from the shared data path (no UI-only store); secrets redacted in view + logs. — evidence.

## 5. Console — CLI (omc parity)
- [ ] CLI1–CLI8 in the parity table implemented (`status`/`programs list`/`work list`/`hunt start
  --dry-run`/`activity --follow`/`inbox` answer/human+`--json`/interactive console). — evidence.
- [ ] Stable `--json` schema documented; exit codes are a contract; honors `BB_HUGE_URL`/`DEV_KEY`
  with a clean error on a bad port/key. — evidence.

## 6. Report → submit / save
- [ ] Confirmed finding → draft snapshot + platform rewrite for HackerOne (markdown) and
  bugbounty.sa (Quill via `bbsa`). — evidence: copy-ready report on each.
- [ ] Local save path works headless. — evidence.
- [ ] External submit is operator-gated; `bbsa reports push` disabled unless `BBSA_ALLOW_PUSH=1` +
  `--agree`, never persisted; duplicate check first. — evidence: submit impossible without the gate.

## 7. Multi-SDK (only if Codex/OpenCode enabled)
- [ ] Claude reference backend fully passes (required). — evidence.
- [ ] Codex/OpenCode adapters pass live worker + console parity. — evidence (or N/A, explicitly).
- [ ] `sync_codex_harness.py`/`sync_opencode_harness.py` produce copies that pass `--check`. — evidence.

## 8. Evaluation & benchmarking
- [ ] Reasoning evaluator: N repeats/scenario, journaled, rate-limit-safe, passes the rubric. — evidence.
- [ ] Provider/field workflow matrix runs clue-free; promotion decision recorded. — evidence.
- [ ] Metrics derivable: signal→finding conversion, prioritization hit rate, cost per finding. — evidence.

## 9. Live end-to-end proof (the headline)
- [ ] On a real in-scope program: install → autonomous hunt → confirmed finding → report →
  **operator-approved submit OR local save**, observed live in the console. — evidence: recording +
  the resulting portal records + report.
- [ ] Zero scope-guard violations and zero un-gated external actions during the run. — evidence.
- [ ] Evidence trail + memory checkpoint preserved. — evidence.

## 10. Repository health
- [ ] Full test suite + `python -m compileall -q app mcp_server.py` pass. — evidence.
- [ ] Memory index + graph rebuilt; a `graphify query` retrieves a note created during the build. — evidence.
- [ ] `documentations/system/*` + each subsystem `CHANGELOG.md` updated; this task folder's
  `short-term-goals.md` reflects final state. — evidence.
- [ ] Committed on a branch with the project commit trailer; `git diff --check` clean. — evidence.

## 11. Constraints honored throughout (spot-audit)
- [ ] Scope guard enforced everywhere · operator gate on all external actions · portal/continuity is
  the source of truth · no speculative infra added · dual-audience surfaces (human + agent) intact.
  — evidence: audit notes.

---

**Sign-off:** when all boxes are `[x]` with evidence, the system is live and usable end to end. Record
the sign-off (date, the real program used, the run recording, the commit) at the bottom of
`short-term-goals.md` under `## Current truth`. Until then, the goal is not done.
