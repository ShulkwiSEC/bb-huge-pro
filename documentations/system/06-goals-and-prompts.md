# 06 — Goals & dynamic prompts (the autonomy brain)

Three mechanisms let the loop run without manual prompting: a **priority signal** (what to do
next), a **goal stack** (what "done" means and the ordered path to it), and a **dynamically
assembled system prompt** (who the agent is *for this hunt*). Modeled on `oh-my-ctf` (see
[../sdk-references/oh-my-ctf-prior-art.md](../sdk-references/oh-my-ctf-prior-art.md)). A fourth
mechanism — the **dynamic driving prompt + self-continuation** (§4, built) — turns these into an
actual hands-off loop.

## 1. Prioritization — the one schema gap
Every hunt step maps to an existing record except **"sort promising gates"**. That judgment lives
only in the agent's head and vanishes between sessions. Fill it on the record that already holds
raw surface:

- Add `priority` (`hot|warm|cold`) + a one-line `rationale` to **`Observation`** (`app/models.py`
  + a migration in `app/migrations.py`). `confidence` (is the signal real?) stays — it's a
  different axis from `priority` (is it worth my time?).
- The number lets the queue order work; the **rationale is why**, and that is what must survive.
  ("admin API, no rate limit, reflects user input.")
- No scoring engine. The agent sets it by judgment, informed by `memory/heuristics/`
  ([05](05-memory.md)). The queue (`bb_get_next_work_item`) reads it to pick next.

Related behavior rules (no schema change): a `closed` Observation carries a dead-end rationale and
a retest-guard (don't hypothesize on an already-`closed` surface); a new asset re-enters as a fresh
prioritized Observation ([02-lifecycles.md](02-lifecycles.md) Lifecycle B loop-back).

## 2. The goal stack — long + short term (files, not code)
Per program, two files in the workspace (`programs/<slug>/`), read at session start:

**`long-term-goal.md`** — durable, rarely changes:
- The outcome ("hunt <program> to agreed depth; every in-scope high-value surface tested or
  explicitly ruled out").
- **Required behavior** (reconcile checkpoints, verify specialist evidence, escalate only genuine
  blockers, stop repeating failed approaches, finish repro→report→memory).
- **Completion gates** (numbered, provable — e.g. "every `hot` Observation is `closed` or
  `promoted`; every confirmed Finding has a submission-ready draft").
- **Non-goals** (no out-of-scope testing, no fan-out as a substitute for reasoning).

**`short-term-goals.md`** — live continuation checklist:
- `## Completed` / `## In progress — do next` / `## Pending` / `## Current truth` (reconciled
  state) / `## Stop conditions`.
- Contract: read long-term → continue the **first incomplete, currently-safe** short-term item →
  update it with evidence + the exact next action → never claim the long-term goal done until every
  gate is proven.

This is the executable form of prioritization: the short-term list **is** the prioritized queue in
prose, and it maps onto `.bb-hunt-progress`. The lead advances one item per loop iteration
([03-workflows.md](03-workflows.md) L0).

## 3. Dynamic system-prompt assembly
Don't hand-write a system prompt per program. Assemble it per hunt, the way `oh-my-ctf`'s
`providers/instructions.py::solver_instructions(category, backend)` does:

```text
inputs:  program field (web|mobile|binary|source_code) + techstack + platform + backend
         │
         ├─ role        = field/techstack → role (e.g. "web", "mobile", "source_review")
         ├─ coordinator = the specialist agent name for that role
         ├─ skills      = the skills to PRELOAD (role-first, then cooperative, then lifecycle)
         └─ harness_dir = .claude | .codex | .opencode   (agent reads only its own namespace)
output:  a short BASE persona/SOP string, formatted with those, + a "routing" block
         (playbooks stay on disk and load on demand — never inline the whole methodology)
```

Wiring to the Claude Agent SDK (see [../sdk-references/claude-agent-sdk.md](../sdk-references/claude-agent-sdk.md)):
- Pass the assembled string as `systemPrompt: { type:"preset", preset:"claude_code", append:<assembled> }`
  — keeps safety rails, adds the bb-huge persona.
- Pass the role-picked skills as `AgentDefinition.skills` for the coordinator; leave the rest
  invocable via the Skill tool.
- Load `.claude/` (CLAUDE.md, rules, agents) via `settingSources: ["project","user"]`.
- Use `excludeDynamicSections: true` for prompt-cache reuse across programs/machines.

Why this matters for autonomy: the agent's identity, tools, and loaded knowledge are derived from
the *target*, not typed by a human — the precondition for "works without me."

## 4. Dynamic driving prompt + self-continuation (built)
The system prompt (§3) says *who the agent is*; it is stable and prompt-cached. What changes every
iteration is the **driving prompt** — the user message. Instead of one static paragraph
(the old `worker.py::DEFAULT_PROMPT`), `app/providers/instructions.py::driving_prompt(program, state)`
assembles a compact **live situation report** from portal state the worker fetches over REST:

- budget/turns/elapsed · pipeline counts · `hot_untested` count
- top ~5 untested (open/testing) hot→warm Observations as `#id [priority] title — rationale`
- open coverage gaps (`endpoint × vuln_class, resume check #id`)
- answered-but-unapplied Inbox messages · current `short-term-goals.md` item · last scope-denial
- a single "advance ONE item, capture evidence, stay in scope" instruction

IDs + one-line rationale only — the agent pulls full records on demand (`bb_get_observation`, …):
just-in-time retrieval, not context flooding (Anthropic "context engineering"; IACT "dynamic
instruction injection"). Empty state (fresh program) → the recon-first seed prompt.

**Self-continuation**: when the session goes idle the worker calls `next_driving_prompt` (symmetric
to the existing `next_operator_message`), which re-reads state and returns a freshly-assembled
prompt that re-queries the *same resumable session* (context + SDK compaction carry over) — or
`None` to stop. Stop conditions: `hunt_state_is_idle` (no untested hot/warm Observation, no ready
coverage check, no pending work item), budget reached, `BB_HUGE_MAX_ITERATIONS` cap (default 12), or
the overall time limit. Operator messages still interrupt. Wired through all three providers'
`run_hunt`; each auto-continuation emits a `self_continue` console event.

## The three together (one loop iteration)
```text
read long-term-goal.md ─► pick first incomplete short-term item
        │                          │
        │                 assemble system prompt from program field/techstack
        ▼                          ▼
 query highest-priority Observation ─► run the SDK loop with role coordinator + skills
        │                                        │
        └──────── update short-term-goals.md + Observation priority + memory ◄────┘
```
