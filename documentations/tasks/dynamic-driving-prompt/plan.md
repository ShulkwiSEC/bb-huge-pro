# Plan — dynamic driving prompt + self-continuation

Context / references: `documentations/system/06-goals-and-prompts.md` (this fills the [design]
gap for the driving prompt), `documentations/sdk-references/oh-my-ctf-prior-art.md`,
Anthropic "Effective context engineering for AI agents", IACT "dynamic instruction injection".

Design in one line: **system prompt stays stable + cached; the per-iteration user message becomes a
live situation report; the worker re-sends it from fresh state each idle, until a stop condition.**

All three providers already share the loop shape `current = prompt; while current: <run turn>;
if operator msg → current = it; else break`. Self-continuation = replace that `break` with
"ask for the next driving prompt; continue if it returns one, else stop" — symmetric with the
existing `next_operator_message` callback.

## Step 1 — `app/providers/instructions.py`: add `driving_prompt(program, state)`
Pure function (no I/O), so it unit-tests without a portal. `state` is a plain dict the worker fills
from REST. Build a compact markdown situation report:

    # Situation (iteration {n})
    Budget: ${cost:.2f} / ${budget} · turns {turns}/{max_turns} · ~{elapsed_min}min
    Pipeline: {obs} observations ({hot_untested} hot untested) · {hyp} hypotheses · {find} findings
    Do next (current short-term goal): "{goal_item}"

    Top untested observations — pick ONE, skip anything `closed`/`promoted`:
      #{id} [{priority}] {title} — {rationale}     (top ~5, hot before warm)
    Open coverage gaps: {endpoint} × {vuln_class} (resume check #{id})   (top ~5)
    Answered operator inbox (apply, then continue): #{id} "{subject}"     (if any)
    Recent blocker: {scope_denial_or_error}                              (if any, last 1)

    → Advance ONE item now: test it, capture request/response evidence in the portal, log/prioritise
      any new signal, update short-term-goals.md. Stay strictly in scope; never submit externally.

Rules: include only sections with data; cap each list to ~5; print IDs + one-line rationale only
(the agent pulls full records via `bb_get_observation`/`bb_get_finding` — just-in-time). When `state`
has no observations/coverage/work at all, return the recon-first fallback (the old DEFAULT_PROMPT
text) so a fresh program still starts. Keep it < ~250 tokens.

Also add `hunt_state_is_idle(state) -> bool`: True when no untested hot/warm Observation AND no ready
coverage check AND no pending work item — the "nothing actionable left" stop signal.

## Step 2 — `app/worker.py`: fetch state + build the `next_driving_prompt` callback
Add `_get_hunt_state(base, dev_key, program_id) -> dict` that GETs and reduces to the dict Step 1
needs (reuse existing helpers + `requests`):
- `GET /programs/{id}/observations?status=open` and `?status=testing` → hot/warm untested list + counts.
- `GET /programs/{id}/coverage` → `summary.incomplete_checks` + a few `planned`/`testing`/`blocked` rows.
- `GET /inbox?program_id={id}&status=answered` → answered messages (worker marks applied via progress;
  for v1 just surface them).
- `GET /programs/{id}/agent-session` → accumulated `cost`, `turns`.
- pipeline counts from observations/hypotheses/findings list endpoints (or `/stats`).
- `short-term-goals.md` current item: first line under `## In progress — do next` in the workspace file.
- elapsed: worker start monotonic clock.

Build `next_driving_prompt()` as an async callback (mirrors `_operator_message_reader`):
1. fetch fresh state; 2. stop (return `None`) if `hunt_state_is_idle(state)` OR accumulated cost ≥
budget OR iteration ≥ `BB_HUGE_MAX_ITERATIONS` (env, default e.g. 12) OR elapsed ≥ timeout; 3. else
increment iteration and return `driving_prompt(program, state)`.

Seed the initial prompt: `prompt = prompt_arg or driving_prompt(program, _get_hunt_state(...))`.
Pass `next_driving_prompt=next_driving_prompt` into `rt.run_hunt(...)` alongside the existing
`next_operator_message`. Keep the outer `asyncio.wait_for(timeout_seconds)` as the hard ceiling.

## Step 3 — wire the callback into the three providers (continue instead of `break`)
Thread `next_driving_prompt=None` through `run_hunt` signatures in `runtime.py`, `codex.py`,
`opencode.py`.

- **codex.py / opencode.py**: in the post-turn branch where there's no operator message, replace the
  bare `break` with:
      nxt = await next_driving_prompt() if next_driving_prompt else None
      if nxt: current = nxt; on_event({"type":"system","subtype":"self_continue","payload":{}}); continue
      break
- **runtime.py (`claude`)**: `_run_steerable` — before the final `return`, if `next_driving_prompt`
  is set, `nxt = await next_driving_prompt()`; if `nxt`: emit `self_continue`, `await
  client.query(nxt)`, `continue`; else `return`. Pass `next_driving_prompt` from `run_hunt` into
  `_run_steerable`. The single `ClaudeSDKClient` session stays open → context + SDK compaction carry
  across iterations (this is why we loop inside the steerable client, not at `hunt()` level).

Add `"self_continue"` to `_KEEP_SYSTEM_SUBTYPES` so the console shows each auto-continuation.

## Step 4 — tests (`tests/`)
- `test_driving_prompt.py` (pure, no portal): state with 2 hot + 1 warm untested obs → asserts the
  hot ids appear before warm, the budget/turns line renders, the "Advance ONE item" line is present;
  empty state → returns the recon-first fallback; `hunt_state_is_idle` true/false cases.
- Extend a worker test (pattern in `tests/test_api.py`/`test_ops.py`): a fake `next_driving_prompt`
  returning one prompt then `None` proves the provider loop runs twice then stops; a state reporting
  no actionable work stops after the seed turn; cost ≥ budget stops.

## Step 5 — docs + memory + commit
- Flip the driving-prompt piece of `documentations/system/06-goals-and-prompts.md` from [design] to
  built, with the `driving_prompt` shape and stop conditions; note it in `system/CHANGELOG.md`.
- Memory checkpoint per `.claude/rules/memory.md`: if the live-dashboard driving-prompt pattern is
  reusable, write the smallest note + `memory/rebuild.sh` + a retrieval query; else record
  "Notes added: none".
- Commit on a branch (not `main`); end the commit message with the required Co-Authored-By line.

## Explicitly out of scope (don't build)
No priority scoring engine (priority stays agent judgment). No schema/migration. No change to system
prompt assembly, the scope guard, or the Stop/Subagent hooks. No new persistence — state is read
from existing REST endpoints each iteration.
