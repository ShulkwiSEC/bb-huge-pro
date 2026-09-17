---
name: lesson-continuity-simplification
description: Researched 12-factor-agents/Anthropic context-engineering principles and simplified bb-continuity by deleting boulder.md and fixing a phase-vocab mismatch (2026-09-17)
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 8a12083b-0864-4438-9b07-f1ba2f245690
  modified: 2026-09-17T13:32:10.036Z
---

Every file under `.claude/rules/` auto-loads into every session's context at
start regardless of whether anything `@`-imports it. `.claude/CLAUDE.md` only
explicitly references a subset of rule files, but the harness dumps the whole
`rules/` directory into context anyway (confirmed: `boulder.md` appeared in
session context despite nothing importing it).

**Why this matters:** a new rule file is not "opt-in" just because nothing
links to it — it's a permanent context-window tax on every session
([[reference_dynamic_prompt_rules]] / Anthropic's context-engineering guidance:
keep the always-loaded prefix to the smallest high-signal token set). Before
adding a new `.claude/rules/*.md` file, check whether the concept already has
a home in an existing rule or in `app/continuity.py`'s state schema — a second
parallel construct describing the same thing (goal/phase/status) in different
vocabulary is strictly worse than extending the existing one, per 12-factor-agents
Factor 5 ("unify execution and business state" — don't maintain a workflow
state object disconnected from where the real state already lives).

**Concrete case (fixed, commit 6ede459):** `boulder.md` defined a goal state
machine (CREATED/ACTIVE/BLOCKED/AWAITING_INPUT/COMPLETED/ABANDONED/RELEASED)
that duplicated `app/continuity.py`'s `phase` enum with different words, and
told agents to persist the same state to three places (continuity file,
`bb_add_note`, graphify). It was also orphaned — no rule or template actually
referenced it. Deleted it; `phase` is the one state machine now.

**How to apply:** when asked to review/simplify agent-facing process docs in
this repo, first grep for whether a proposed new file/section already has an
equivalent elsewhere (`grep -rl <concept> .claude/rules/ .claude/CLAUDE.md`),
and check whether the doc's claims are actually enforced in code
(`app/continuity.py::PHASES` is validated; a rule file's prose is not — the two
had drifted, missing `stopped` from the enforced set even though
orchestration.md documents it as a terminal state). Reconciling a doc against
its enforcing code is a good pattern to repeat.
