# Claude Agent SDK — reference

Source: https://code.claude.com/docs/en/agent-sdk/overview (gathered 2026-09-10)
Docs index (fetch for anything below): https://code.claude.com/docs/llms.txt
Packages: `@anthropic-ai/claude-agent-sdk` (TS), `claude-agent-sdk` (Python). Both bundle a native Claude Code binary.
Auth: API key only — claude.ai login is **not** permitted for third-party agents (per ToS note).

> This is the SDK that runs the same loop as Claude Code. Since bb-huge already lives under
> `.claude/` (skills, agents, rules, CLAUDE.md), this is the lowest-friction target: the SDK
> loads all of it via `settingSources`.

---

## 1. The agent loop (autonomous, no manual prompting)
Docs: /docs/en/agent-sdk/agent-loop

- One `query(prompt, options)` call runs the **full loop to completion**: Claude evaluates →
  calls tools → gets results → repeats → returns when it emits text with no tool calls. No
  per-step prompting needed. This is exactly the "fully autonomous" property.
- A "turn" = one round trip that includes tool calls. Multi-turn happens automatically inside
  one `query()`.
- **Message stream** (iterate to completion, don't break early):
  - `SystemMessage` subtype `init` (session metadata, tool list, MCP server statuses)
  - `AssistantMessage` (one per content block: text or tool_use)
  - `UserMessage` (tool results fed back)
  - `StreamEvent` (only if partial messages enabled)
  - `ResultMessage` (final: `subtype`, `result`, `session_id`, `total_cost_usd`, `usage`, `num_turns`, `stop_reason`)
- **Stop controls** (fields on `ClaudeAgentOptions` / `Options`):
  - `max_turns` / `maxTurns` — cap tool-use round trips
  - `max_budget_usd` / `maxBudgetUsd` — cap spend (**includes subagent spend**)
  - `effort` — `low|medium|high|xhigh|max` reasoning depth (per-session or per-subagent)
  - `model` — pin e.g. `claude-opus-5` / `claude-sonnet-5`
- Result subtypes: `success`, `error_max_turns`, `error_max_budget_usd`, `error_during_execution`, `error_max_structured_output_retries`. Single-shot `query()` **raises** after an error result — wrap in try/except.

### bb-huge fit
A single hunt = one `query()` with `max_budget_usd` set (production default). The lead's queue
loop maps to repeated `query()` calls resuming the same session, or one long autonomous run.

---

## 2. Sessions & continuity
Docs: /docs/en/agent-sdk/sessions

- A session = conversation history (prompts, tool calls, results). Written to disk automatically
  at `~/.claude/projects/<encoded-cwd>/<session-id>.jsonl` (or `$CLAUDE_CONFIG_DIR/projects/`).
- Capture `session_id` from `ResultMessage` (both SDKs) or the init `SystemMessage` (TS direct field; Python nested in `.data`).
- **Continue / Resume / Fork** (options on `query()`):
  - `continue_conversation=True` / `continue: true` — resume most recent session in cwd, no ID needed.
  - `resume=<session_id>` — resume a specific session (needed for multi-hunt / per-program).
  - `fork_session=True` / `forkSession: true` (with `resume`) — branch history into a new session ID; original untouched. Good for falsifiable branches.
- Python `ClaudeSDKClient` (async context manager) auto-tracks session across `client.query()` calls. TS uses `continue: true`.
- **Sessions persist conversation, NOT filesystem.** File changes need `file-checkpointing` separately.
- Cross-host resume: `session_store` / `sessionStore` adapter mirrors transcripts to your backend, OR move the `.jsonl`, OR (most robust) **don't rely on resume — capture results as app state and pass into a fresh prompt.**
- Enumerate/manage: `list_sessions()`/`listSessions()`, `get_session_messages()`, `get_session_info()`, `rename_session()`, `tag_session()`.

### bb-huge fit
Per-program hunt continuity → one session ID per program, stored in `.bb-hunt-progress`.
But per our memory rules, **the portal is source of truth** — treat session resume as a
convenience, not the memory. "Don't rely on session resume" matches our existing discipline.

---

## 3. Context management / automatic compaction
Docs: agent-loop#the-context-window

- Context accumulates across all turns (system prompt + tool defs + history + tool outputs).
- When it nears the limit the SDK **auto-compacts**: summarizes older history, keeps recent
  exchanges. Emits `SystemMessage`/`SDKCompactBoundaryMessage` subtype `compact_boundary`.
- **Compaction drops early instructions** — persistent rules must live in CLAUDE.md (re-injected
  every request), NOT in the initial prompt. (We already do this: `.claude/CLAUDE.md`, rules/.)
- Customize: a "Summary instructions" section in CLAUDE.md (compactor reads it), `PreCompact` hook, or manual `/compact`.
- Keep context lean: **use subagents for subtasks** (their transcript stays isolated; only final
  message returns), scope tools per subagent, use MCP tool search, lower effort for routine work.

### bb-huge fit
This is the mechanism behind "no manual memory scaling": long hunts self-compact, and durable
facts survive because they're in CLAUDE.md + the portal, not the transcript.

---

## 4. Subagents / orchestration (first-class)
Docs: /docs/en/agent-sdk/subagents

- Define via `agents` param (programmatic, recommended) OR `.claude/agents/*.md` files (we already have these: recon-agent, identity-manager, validator, chain-builder, report-writer, web3-auditor). Programmatic overrides same-named file agents.
- `AgentDefinition` fields: `description` (when to use — Claude auto-matches), `prompt` (system prompt), `tools` (allowlist; omit = inherit all), `disallowedTools`, `model` (`opus|sonnet|haiku|inherit|<id>`), `skills` (preload), `memory` (`user|project|local`), `mcpServers`, `maxTurns`, `background`, `effort`, `permissionMode`, `initialPrompt`.
- **Context isolation**: non-fork subagent starts fresh — receives ONLY its system prompt + the Agent-tool prompt string + project CLAUDE.md. Does NOT see parent history. Only its **final message** returns to parent. (This is the mechanism our handoff contract already assumes.)
- Invoked via the `Agent` tool (needs `"Agent"` in allowedTools). Auto-invoked by `description` match, or explicitly by name in the prompt.
- Parallelism: subagents run in background by default; multiple run concurrently.
- **Caps** (env via `env` option + query option):
  - `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` (default 3; set 1 to stop nesting)
  - `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` (default 20)
  - `maxBudgetUsd` / `max_budget_usd` (subagent spend counts)
- **Opus 5 delegates aggressively** — with `claude_code` preset it auto-adds a "don't delegate unless asked" line; with a custom prompt you must add it yourself + set the caps.
- Resume a subagent: capture `session_id` + parse `agentId:` from the Agent tool result, then `resume` the session and name the agent in the prompt. (Built-in Explore/Plan are one-shot, no agentId.)
- **Scale beyond a few: the `Workflow` tool** (TS SDK v0.3.149+) moves orchestration of dozens–hundreds of agents into a script outside conversation context. Docs: /docs/en/workflows.

### bb-huge fit
Direct match to `.claude/rules/orchestration.md`: lead = main `query()`, specialists = `agents`.
Our `coordinators.json` routing + handoff contract already fits the isolation model. Caps map to
our "at most three parallel workers" rule.

---

## 5. MCP / tools
Docs: /docs/en/agent-sdk/mcp

- Register servers in `mcpServers` option (in code) or `.mcp.json` (loaded via `settingSources: ["project"]`).
- Transports: **stdio** (command+args — this is our `mcp_server.py`), **http/sse** (url+headers), **SDK/in-process** (`createSdkMcpServer`, never delays first turn).
- Tool naming: `mcp__<server>__<tool>`. **Must be allowlisted**: `allowedTools: ["mcp__bb-huge__*"]`. NOTE: `acceptEdits` does NOT auto-approve MCP tools; prefer explicit `allowedTools` wildcard over `bypassPermissions`.
- Init message reports per-server `status`: `pending|connected|failed|needs-auth|disabled`. `pending` ≠ failure. Check `failed`/`needs-auth`. Reconnect: `reconnectMcpServer()` / `reconnect_mcp_server()`.
- **MCP tool search** (on by default) defers tool schemas to save context — matters since our server has ~90 tools.
- Output >25k tokens is spilled to a file (raise with `MAX_MCP_OUTPUT_TOKENS`). Timeouts: `MCP_TIMEOUT`, `MCP_TOOL_TIMEOUT`.

### bb-huge fit
`mcp_server.py` (stdio) plugs in unchanged: `mcpServers: { "bb-huge": { command: "python", args: ["mcp_server.py"] } }` + `allowedTools: ["mcp__bb-huge__*"]`. Tool search keeps our ~90 tools from bloating context.

---

## 6. System prompts / memory loading
Docs: /docs/en/agent-sdk/modifying-system-prompts

- Three starting points: **minimal default** (tool-calling only — omits safety/env), **`claude_code` preset** (full CLI prompt), **custom string**.
- `systemPrompt: { type: "preset", preset: "claude_code", append: "..." }` keeps everything and layers our instructions — lowest risk.
- **CLAUDE.md loads via `settingSources`**: `"project"` → `CLAUDE.md` / `.claude/CLAUDE.md`; `"user"` → `~/.claude/CLAUDE.md`. Default `query()` enables both. Injected into conversation (not system prompt), so works with any prompt and survives as project context.
- Skills, commands, hooks also load from `.claude/` via setting sources.
- Cache: `excludeDynamicSections: true` makes the system prompt identical across cwds/machines (moves env context to first user message) → cache reuse across a fleet.

### bb-huge fit
Our whole `.claude/` tree (CLAUDE.md, rules, skills, agents) loads automatically with
`settingSources: ["project", "user"]`. An autonomous hunter is "different permission model +
partly non-coding" → likely `claude_code` preset **with `append`** for the bb-huge persona,
rather than a fully custom prompt (keeps safety rails).

---

## 7. Hooks (lifecycle callbacks)
Docs: /docs/en/agent-sdk/hooks

`PreToolUse` (validate/block), `PostToolUse` (audit/side effects), `UserPromptSubmit` (inject
context), `Stop` (validate result / save state), `SubagentStart`/`SubagentStop` (track parallel
results), `PreCompact` (archive transcript). Run in your process, don't consume context, can
short-circuit tool calls.

### bb-huge fit
`PreToolUse` = enforce scope guard before any network tool. `Stop` = mandatory end-of-task
memory checkpoint. `SubagentStop` = record specialist handoff. `PostToolUse` = auto-log evidence.

---

## Key gotchas
- Single-shot `query()` **raises** after an error result — always try/except.
- Compaction drops early prompt instructions → durable rules go in CLAUDE.md.
- MCP tools need explicit `allowedTools`; permission modes alone won't approve them.
- `bypassPermissions` can't run as root on Unix; reserve for isolated containers.
- Opus 5 over-delegates — set subagent caps + delegation instruction.
