# Agent SDK references — for bb-huge autonomous orchestration

Curated reference for the three SDKs we may build the autonomous bb-huge hunter on.
Gathered 2026-09-10. These are **planning/implementation references**, not tutorials —
each file distills the parts that matter for *our* shape: a fully autonomous loop, no
manual prompting, structured memory that grows on its own (the bb-huge portal), and a
lead + specialist orchestration model.

## Files
- [claude-agent-sdk.md](claude-agent-sdk.md) — Anthropic Agent SDK (TS + Python). Closest fit; we already run under Claude Code + `.claude/`.
- [codex-sdk.md](codex-sdk.md) — OpenAI Codex SDK (TS + Python). Thread-based, sandbox presets.
- [opencode-sdk.md](opencode-sdk.md) — OpenCode SDK (TS only). Server/client, session-based.

## How the three compare on the axes we care about

| Axis | Claude Agent SDK | Codex SDK | OpenCode SDK |
|---|---|---|---|
| Languages | TS + Python | TS + Python | TS only |
| Unit of continuity | **session** (`session_id`, resume/fork) | **thread** (`thread.id`, resumeThread) | **session** (`session.create`, id) |
| Autonomous loop | built-in agent loop; `query()` runs to completion | `thread.run()` / `runStreamed()` | `session.prompt()` |
| Subagents / multi-agent | **first-class** (`agents` param, `Agent` tool, filesystem `.claude/agents/`) | via MCP / process orchestration | primary + subagents (`mode`, Task tool) |
| Tool boundary | MCP + built-in tools; `allowedTools` | MCP | MCP + built-in; per-agent `permission` |
| Autonomy safety | `permissionMode` (`auto`, `dontAsk`, `bypassPermissions`) | `Sandbox` presets (read_only/workspace_write/full_access) | per-agent `permission` allow/ask/deny + globs |
| Context mgmt | **automatic compaction** + subagent isolation | thread-managed | `session.summarize()` |
| Memory loading | CLAUDE.md / `.claude/` via `settingSources` | `~/.codex/` config | `opencode.json` / `.opencode/` |

## The one architectural conclusion for bb-huge

All three give us the same three primitives we need, under different names:
1. **A resumable unit of context** (session/thread) → maps to a bb-huge *hunt continuity*.
2. **Subagent isolation** → maps to our lead + specialist (recon/identity/validator/…) model.
3. **MCP tool boundary** → our `mcp_server.py` is already the memory/state layer; every SDK
   consumes it the same way. **The portal is the durable memory; the SDK session is disposable.**

Design implication we already reached: don't rely on session/thread transcript as memory
(it compacts/summarizes and is host-local). Structured state lives in the bb-huge portal via
MCP; the SDK loop just drives it. This is the "no manual memory growth" property — agents
write Observations/Hypotheses/Findings as they work.
