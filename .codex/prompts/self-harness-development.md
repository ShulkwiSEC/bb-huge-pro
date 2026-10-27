---
description: Diagnose, plan, execute, and evaluate one evidence-backed improvement to the Codex harness
argument-hint: [FOCUS="<capability or defect>"] [DRY_RUN=1]
---

# Self-Harness Development

Run one bounded improvement cycle against the Codex harness in this repository.
Options supplied by the operator: `$ARGUMENTS`. Bias diagnosis toward `FOCUS`
when supplied. If `DRY_RUN=1`, stop after the Plan phase and change nothing.

```mermaid
flowchart TD
    T[Trigger: observed weakness or failed evaluation] --> D[Diagnose]
    D --> R{Gap reproduced with evidence?}
    R -- No --> N[Record no change and the evidence]
    R -- Yes --> P[Plan the smallest root-cause fix]
    P --> A{Acceptance check is measurable?}
    A -- No --> D
    A -- Yes --> X[Execute]
    X --> E[Evaluate]
    E --> V{Acceptance checks pass?}
    V -- No --> D
    V -- Yes --> L[Log result and next candidate]
```

## Operating constraints

- Make one capability improvement per cycle. Prefer deletion, reuse, or a small
  correction over another abstraction, agent, skill, hook, or dependency.
- Treat the current worktree as authoritative. Preserve unrelated edits and do
  not commit, push, submit, install global software, contact targets, or mutate
  live bounty records without explicit operator authorization.
- `.claude/`, `.codex/`, and `.opencode/` are three independently hand-authored
  harnesses — none generated from another (see
  `.claude/rules/harness-integrity.md`). A shared rule/agent/skill/reference/
  hook change touching other providers too must be hand-applied to each
  harness's own tree, in its own native format; `scripts/sync_*_harness.py`
  are deprecated and must not be run.
- Codex-only reusable prompts belong in `.codex/prompts/`; activate them with
  `python3 scripts/install_codex_prompts.py`.
- A change is incomplete until a runnable check proves the intended behavior.

## Phase 1 — Diagnose

Establish the real gap before proposing work.

1. Read `CLAUDE.md`, the applicable `.codex/rules/`, `PROGRESS.md`, and
   `.codex/prompts/self-improve.log.md`.
2. Inspect only the relevant harness surfaces:
   - `.codex/config.toml` for agents, hooks, reasoning, and MCP configuration;
   - `.codex/agents/`, `.codex/skills/`, `.codex/rules/`, and `.codex/prompts/`;
   - recent `gym/results/*/scorecard.json`, acceptance artifacts, failing tests,
     and `memory/inbox/harness-feedback/` reports;
   - a targeted Graphify query for the symptom and likely owner.
3. Reproduce the weakness with the smallest safe check. Separate:
   - a real capability failure;
   - a configuration or discovery failure;
   - a measurement/diagnostic defect; and
   - an unsupported expectation.
4. Record: expected behavior, actual behavior, evidence, root cause, affected
   workflow, and confidence. Search for an existing report before creating one.

Diagnosis exits only when the gap is reproduced or evidence shows no change is
needed. Do not implement a plausible fix for an unverified symptom.

## Phase 2 — Plan

Choose the first rung that solves the reproduced root cause:

1. Remove the unnecessary behavior.
2. Reuse an existing rule, skill, helper, hook, test, or native Codex feature.
3. Correct the shared choke point used by all affected callers.
4. Add the minimum new code or documentation only when the earlier rungs fail.

The plan must name:

- one change and its canonical owner path;
- the affected providers and regeneration step;
- safety and compatibility constraints;
- one primary acceptance check plus any required parity check;
- rollback as `git diff` reversal unless stateful migration requires more; and
- confidence with the strongest alternative explanation.

Every proposed edit must also name its verifier, the expected improvement, and
the behaviors at risk. Treat the evaluator, runner, model selection, permissions,
budgets, and trace store as read-only; only the declared harness surface may
change.

When `DRY_RUN=1`, output the diagnosis and plan now, then stop.

## Phase 3 — Execute

1. Apply the smallest root-cause change with `apply_patch`.
2. Preserve user edits and keep secrets, credentials, private responses, and PII
   out of prompts, logs, tests, and memory.
3. For shared harness content, hand-apply the equivalent change to `.claude/`
   and `.opencode/` too, each in its own native format; verify each copy
   parses/reads correctly for its own provider.
4. For a new Codex prompt, edit `.codex/prompts/<name>.md` and run
   `python3 scripts/install_codex_prompts.py`.
5. Add one focused regression check for non-trivial logic. Do not add a framework
   or broad suite for a documentation-only change.
6. If a reproducible harness defect remains unshipped, create or update one
   deduplicated report under `memory/inbox/harness-feedback/`.

Do not broaden the cycle when adjacent defects appear. Record the highest-value
next candidate and finish the selected improvement.

## Phase 4 — Evaluate

Evaluate against evidence, not intent.

1. Run the focused behavioral check that failed before the change.
2. Run the harness parity tests when shared harness content changed:
   ```bash
   python3 -m unittest tests.test_harness_parity -v
   ```
3. Run the smallest relevant test suite in `.venv`; use a live bounded acceptance
   test only when unit or structural checks cannot prove runtime discovery.
4. Compare the same metric before and after on both a held-in case that exposed
   the gap and a held-out regression case. Accept only when the held-in result
   improves, the held-out result does not regress, and the evaluator/runner/model
   configuration stayed fixed.
5. Record a verifier-grounded failure signature: terminal verifier cause, the
   agent behavior that caused it, and the reusable mechanism/component involved.
   Do not cluster or fix failures from a shared surface symptom alone.
6. Run `git diff --check`. Rebuild and retrieval-test Graphify when memory,
   documentation, skills, or rules changed.
7. Append one line to `.codex/prompts/self-improve.log.md` with the date, gap,
   change, evidence, and next candidate.

If evaluation fails, feed the new evidence back into Diagnose. Stop after three
equivalent no-progress attempts and report the exact blocker; never relabel a
failed check as success.

## Required final output

Return this compact record:

```text
DIAGNOSIS: <reproduced gap and root cause>
PLAN: <single selected change and acceptance check>
EXECUTION: <changed paths, or none for DRY_RUN>
EVALUATION: <commands and real pass/fail results>
STATE: <complete|no-change|blocked>
NEXT: <one candidate, owner, and expected evidence>
```

## Reusable invocation SOP

### One-time activation

From the repository root:

```bash
python3 scripts/install_codex_prompts.py
```

Restart Codex or start a new chat so it reloads custom prompts.

### Bounded improvement cycle

```text
/prompts:self-harness-development FOCUS="exploitation proof depth"
```

Plan without editing:

```text
/prompts:self-harness-development FOCUS="specialist routing" DRY_RUN=1
```

### Persistent goal cycle

Use Codex's built-in goal command with this file as the detailed contract:

```text
/goal Execute @.codex/prompts/self-harness-development.md with FOCUS="<capability or defect>"; continue until its evaluation passes or it records a genuine blocker.
```

Use `/goal` to inspect progress and `/goal clear` after the cycle reaches a
terminal state. `/goal initiate ...` is not a Codex command.
