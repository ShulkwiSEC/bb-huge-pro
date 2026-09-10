# 07 — The multi-SDK harness & autonomous worker

How the autonomous layer drives the portal. Detailed SDK references (Claude/Codex/OpenCode +
oh-my-ctf prior art) are in [../sdk-references/](../sdk-references/README.md); this file is the
bb-huge-specific plan. Most of it is **[design]** — the current system is agent-in-the-loop via
Claude Code; the roadmap is [../AUTOMATION_ROADMAP.md](../AUTOMATION_ROADMAP.md).

## Why three SDKs, and the sync rule
The user runs Claude Agent SDK, Codex SDK, and OpenCode SDK. **Do not maintain three harnesses.**
Author one canonical harness (`.claude/`: agents, rules, skills, coordinators, MCP catalog) and
**generate** the other two, exactly as `oh-my-ctf` does with
`scripts/sync_codex_harness.py` / `sync_opencode_harness.py` (path + frontmatter rewrites, then
run both `--check` modes). Provider-only context stays in `.codex/` / `.opencode/`.

> bb-huge does not have these sync scripts yet — building them is the first
> [08-development-lifecycle.md](08-development-lifecycle.md) task if/when the Codex/OpenCode
> backends are wired. Until then, `.claude/` is the only harness.

## The common shape (all three SDKs)
Each SDK gives the same three primitives under different names (see the comparison table in
[../sdk-references/README.md](../sdk-references/README.md)):
1. A **resumable unit of context** (Claude *session* / Codex *thread* / OpenCode *session*) → one
   per active program, ID stored against the program, resumed after restart.
2. **Subagent isolation** → the lead + specialist model ([01](01-architecture.md), [03](03-workflows.md)).
3. **An MCP tool boundary** → `mcp_server.py`, consumed identically by all three.

**The portal is durable memory; the SDK session/thread is disposable.** Don't rely on the
transcript to recover state — use `.bb-hunt-progress`(`.jsonl`) and the portal.

## The autonomous worker (per program) **[design]**
Following AUTOMATION_ROADMAP §1–3, using the Claude Agent SDK as the reference implementation:

```text
for each active program:
  options = {
    cwd: programs/<slug>/,
    systemPrompt: assembled per hunt (see 06),           # persona + role routing
    settingSources: ["project","user"],                  # loads .claude/ + CLAUDE.md
    mcpServers: { "bb-huge": { command:"python", args:["mcp_server.py"], env:{BB_HUGE_URL, DEV_KEY} } },
    allowedTools: ["mcp__bb-huge__*", "Read","Bash",...], # explicit — MCP needs allowlisting
    agents: { <role-coordinator>: {...}, ... },           # specialists as AgentDefinitions
    maxBudgetUsd: <per-program ceiling>,                  # subagent spend counts
    hooks: { PreToolUse: scopeGuard, Stop: memoryCheckpoint, SubagentStop: recordHandoff },
    resume: <stored session id> | continue,
  }
  run query(prompt = first incomplete short-term goal, options)  # runs the whole loop to completion
```

### Hooks are the safety + memory enforcement
- `PreToolUse` — **deny** any network/tool action against an out-of-scope target (check
  `scope.yaml`), recursive helper delegation, helper lifecycle writes, credential leakage, and
  unapproved report/follow-up submission.
- `Stop` — run the mandatory end-of-task **memory checkpoint** ([05](05-memory.md)).
- `SubagentStop` — record the specialist handoff into continuity.

### Durable execution (AUTOMATION_ROADMAP §2)
Add agent-session + normalized runtime-event tables, token/cost totals, and start/stop/resume
controls to the existing Flask portal. One asyncio worker + the existing SQLite work-claims/recon
jobs. Checkpoint before compaction/shutdown/retry/provider-error. Add Redis/Celery/WebSockets/a
shared `SessionStore` only when one process + HTTP polling measurably stops being enough (ponytail:
don't import that complexity speculatively).

### Ceilings & recovery (AUTOMATION_ROADMAP §4)
Per-program concurrency, spend, time, and request-rate ceilings. Recover stale claimed work and
interrupted sessions idempotently. Notify on confirmed findings, blocked sessions, approval
requests, platform responses.

## Provider adapters **[design]**
When Codex/OpenCode are wired, mirror `oh-my-ctf`'s split: one adapter module per provider owning
its option shape + event normalization; a shared runtime owning lifecycle. Provider differences
stay in the adapter unless they're a true shared product rule. See
[../sdk-references/codex-sdk.md](../sdk-references/codex-sdk.md) and
[opencode-sdk.md](../sdk-references/opencode-sdk.md) for each one's session/thread/tool specifics.
