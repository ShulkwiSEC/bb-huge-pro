# 06 — Goals & dynamic prompts (the autonomy brain)

Three mechanisms let the loop run without manual prompting: a **priority signal** (what to do
next), a **goal stack** (what "done" means and the ordered path to it), and a **dynamically
assembled system prompt** (who the agent is *for this hunt*). All three are **[design]**, modeled
on `oh-my-ctf` (see [../sdk-references/oh-my-ctf-prior-art.md](../sdk-references/oh-my-ctf-prior-art.md)).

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
