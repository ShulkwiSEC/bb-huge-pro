# oh-my-ctf — prior art for the autonomous bb-huge design

Location: `../oh-my-ctf` (`/data/Work/oh-my-ctf`). Same core idea as bb-huge but specialized
for CTF solving, and **much further built out**. Read it before designing; steal the shape.
Reviewed 2026-09-10.

## What it already is (that bb-huge is heading toward)
- **Tri-harness, one canonical source.** `.claude/` is hand-authored (agents, rules, skills,
  coordinators, MCP catalog). `scripts/sync_codex_harness.py` and `sync_opencode_harness.py`
  generate `.codex/` and `.opencode/` copies with path/frontmatter rewrites. Edit once, sync,
  run both `--check`s. → **This is the answer to "I'll use all three SDKs": don't maintain three,
  author one and generate two.**
- **Per-provider adapter, shared runtime.** `src/oh_my_ctf/providers/{claude,codex,opencode}.py`
  each own one provider's option shape + event normalization; `core/runtime.py` `AgentRuntime`
  owns lifecycle (start/resume/interrupt/stop). Provider differences stay in the adapter.
- **SQLite as durable authority** (`database/db.py`, per-target `.oh-my-ctf-*.db`, WAL, short-lived
  connections) for events, sessions, activity, questions, artifacts, settings, usage. Platform
  challenges stay platform-owned via service adapters. → bb-huge's equivalent is the Flask/portal
  DB; same principle: **DB is truth, transcript is not.**
- **MCP bridge** (`mcp_servers/`) exposes shared platform/Inbox capabilities to subprocess agents —
  bb-huge's `mcp_server.py` is the same role.
- **Operator Inbox**, notification-only Discord — identical to bb-huge.

## The three mechanisms the user asked about (with exact pointers)

### 1. Dynamic system-prompt injection → `providers/instructions.py`
- One short shared `BASE` prompt (the persona + SOP), NOT a giant static prompt.
- `solver_instructions(category, backend)` builds the live prompt at runtime:
  - `BASE.format(harness_dir=f'.{backend}')` — injects the correct harness namespace so the agent
    only reads its own provider's context.
  - `category_role(category)` maps the challenge category → a role (`pwn`, `web`, `crypto`, …).
  - appends a "Category routing" block naming the native coordinator agent (`agent_name(role, backend)`).
- `skill_names(category, platform)` returns which skills to **preload** (category-first, then
  cooperative, then lifecycle skills) — "detailed playbooks stay on disk until needed."
- **Takeaway for bb-huge:** the system prompt is *assembled per hunt* from (field/techstack →
  role → coordinator + skills + harness), not hand-written per program. This is the SDK-level
  hook: pass the assembled string as `append` to the `claude_code` preset, and the category-picked
  skills as `AgentDefinition.skills`.

### 2. Short/long-term goals → `docs/tasks/solver-agent-strengthening/`
A **two-tier goal stack stored as files**, read at session start (not code):
- `long-term-goal.md` — durable outcome, **Required behavior**, **Completion gates** (numbered,
  provable), **Non-goals**. Doesn't change often.
- `short-term-goals.md` — live checklist: `## Completed` / `## In progress — do next` /
  `## Pending` / `## Current truth` (the reconciled state) / `## Stop conditions`.
- Contract (`README.md`): read long-term → continue the *first incomplete, currently-safe*
  short-term item → update it with evidence + exact next action → never claim the long-term goal
  done until every completion gate is proven.
- **Takeaway for bb-huge:** this is exactly the "goal" layer the lifecycle notes are missing. Per
  program: a durable `long-term-goal.md` (what "done hunting this program" means) + a live
  `short-term-goals.md` that the autonomous loop advances one item at a time. Maps onto our
  `.bb-hunt-progress` + the prioritization gap (GAP 1) — the short-term list *is* the prioritized
  queue in prose form.

### 3. Memory organized by cognitive purpose → `.claude/rules/memory.md` + `memory/`
Not domain folders — **purpose** folders, each answering one question:
| Folder | Kind | Answers |
|---|---|---|
| `challenges/<event>/` | episodic | "seen this exact one before?" |
| `patterns/<category>/` | recognition | "what kind of problem is this?" |
| `techniques/<category>/` | procedural | "how do I perform this attack?" |
| `wiki/<category>/` | semantic | "how does this thing actually work?" |
| `playbooks/` | class workflow | "order of operations for X?" |
| `heuristics/` | decision rules | "given these signals, what to prioritize?" |
| `failures/` | ruled-out | "have I already excluded this?" |
| `observations/` | raw facts | inputs, not conclusions |
| `reasoning/` | evidence→hypothesis chains | "how did evidence become a hypothesis before?" |
| `tools/ snippets/ datasets/ checklists/` | practical | reusable assets |
- **Graphify graph over all of it** (`memory/graphify-out/graph.json`): semantic edges (LLM-read)
  + wikilink edges (deterministic `[[link]]` resolution). Rebuilt by `build_memory_index.py` →
  `build_graph_index.py`; incremental; `claude-cli` backend (no API key). Query, don't dump.
- **Retention is mandatory** and framed as competitive edge: consult memory before a task; the
  moment you find a reusable asset, write it to the right purpose folder; run 2 differently-worded
  `graphify query` searches before creating a note (upgrade canonical vs. add referenced
  alternative); rebuild + re-query to confirm one canonical note; record the decision in progress.

## bb-huge's current memory vs. this (the upgrade gap)
bb-huge today (`.claude/rules/memory.md`): Tier A auto-memory + Tier B vault organized by **domain**
(`architecture/ hunting/ operations/ platforms/ tools/ techniques/ patterns/ research/ decisions/
lessons/ programs/<slug>/`). It already has graphify + rebuild. The upgrade is **not a new system** —
it's re-cutting Tier B along cognitive purpose (add `patterns`(recognition) vs `techniques`(procedural)
vs `wiki`(semantic) vs `heuristics`/`failures`/`observations`/`reasoning`), and adopting oh-my-ctf's
mandatory-retention + 2-query-before-write + rebuild-and-verify discipline verbatim. See the design
doc for the concrete mapping.
