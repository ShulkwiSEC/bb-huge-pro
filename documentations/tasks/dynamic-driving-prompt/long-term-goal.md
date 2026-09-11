# Long-term goal — dynamic driving prompt + self-continuation

Make the autonomous hunt worker drive itself from **live state**, not a static opening paragraph.
Today the system prompt (`app/providers/instructions.py::hunt_instructions`) is already assembled
per hunt, but the *driving* prompt is one fixed string (`app/worker.py::DEFAULT_PROMPT`) sent once;
after the first turn-set the worker goes idle and waits for a human ("send a message to resume").

Turn the driving prompt into a **live dashboard** injected each iteration (Anthropic "context
engineering"; IACT "dynamic instruction injection"), and loop it so the worker continues on its own
until explicit stop conditions — "no manual prompting from now on". The stable, prompt-cached system
prompt is unchanged; only the per-iteration user message becomes dynamic.

## Required behavior
- Each iteration's driving prompt is assembled from **live portal state** the worker already fetches
  over REST: budget/turns/time used, pipeline counts, the top untested `hot`/`warm` Observations
  (id + rationale, NOT full bodies), open coverage gaps, answered-but-unapplied Inbox messages, the
  current `short-term-goals.md` item, and the most recent scope-denial/error. ~200 tokens, IDs over
  prose — the agent pulls detail on demand via `bb_get_*` (just-in-time retrieval).
- After a turn-set goes idle, the worker **re-assembles the driving prompt from fresh state and
  re-queries the same resumable session** instead of ending — until a stop condition is met.
- Stop conditions (any true → end cleanly): no actionable queued state left (no untested
  hot/warm Observation AND no ready coverage check AND no pending work item), OR budget/turns/time
  ceiling reached, OR a max-iterations safety cap, OR an operator stop.
- Operator messages still interrupt and steer (existing `next_operator_message` path is preserved).
- Works for the `claude` reference backend; `codex` and `opencode` providers accept the new callback
  with the same loop shape (all three already share `while current:` … `break`).

## Completion gates (done only when ALL true)
1. `instructions.py::driving_prompt(program, state)` exists as a pure function with a unit test
   (given a state dict → asserts hot-observation ids, budget line, and the "do next" line appear;
   empty state → a safe recon-first prompt).
2. The worker seeds iteration 0 with `driving_prompt(initial_state)` and no longer sends the static
   `DEFAULT_PROMPT` (kept only as the empty-state fallback text).
3. Self-continuation loop: worker re-queries with a freshly-assembled driving prompt each time the
   session goes idle, resuming the same provider session, until a stop condition. A test proves the
   loop stops when state reports no actionable work and when the turn/budget cap is hit.
4. All three providers' `run_hunt` accept `next_driving_prompt=None` and continue instead of
   `break` when it returns a prompt (claude fully wired; codex/opencode wired to the same point).
5. No schema change, no scoring engine (priority stays agent-set). System prompt assembly and the
   scope/Stop/Subagent hooks are untouched.
6. `python -m unittest` for the touched modules passes; `compileall` clean; the memory checkpoint is
   run (note the pattern if reusable, else "Notes added: none"); committed on a branch.
