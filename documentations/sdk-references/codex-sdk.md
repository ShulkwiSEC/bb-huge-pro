# OpenAI Codex SDK — reference

Sources (gathered 2026-09-10):
- Docs: https://learn.chatgpt.com/docs/codex-sdk (was developers.openai.com/codex/sdk, 308 → here)
- TS README: https://github.com/openai/codex/blob/main/sdk/typescript/README.md
- Packages: `@openai/codex-sdk` (TS, Node 18+), `openai-codex` (Python 3.10+; `--pre` for prerelease)
- Local skill: `codex-sdk` (architect guidance, scripts, multi-agent orchestration, SQLite memory patterns)

> Thread-based rather than session-based. TS is the mature surface; Python exists (incl. `AsyncCodex`).
> Fits bb-huge as an alternative/second-opinion engine driving the same `mcp_server.py`.

---

## 1. Core classes & thread lifecycle
```typescript
import { Codex } from "@openai/codex-sdk";
const codex = new Codex(options?);          // options: { env, config (dotted overrides), configOverrides (raw TOML) }
const thread = codex.startThread(options?); // options: workingDirectory, skipGitRepoCheck, outputSchema
const threadId = thread.id;                 // persist this for resume
const resumed = codex.resumeThread(threadId);
```
Python:
```python
from openai_codex import Codex, Sandbox        # AsyncCodex for async
with Codex() as codex:
    thread = codex.thread_start(model="gpt-5.6-terra", sandbox=Sandbox.workspace_write)
```

## 2. Running turns (autonomous loop)
- `await thread.run(input, options?)` → buffers to completion. Returns `Turn`:
  - `finalResponse` (TS) / `final_response` (Python)
  - `items` — array of completed work items
- `const { events } = await thread.runStreamed(input, options?)` → async generator of events:
  - `event.type`: `"item.completed"` | `"turn.completed"`
  - `event.item`, `event.usage` (token metrics)
- Calling `run()` again on the same thread **continues the conversation** — this is the autonomous multi-turn continuity.
- `input` = string, or array of `{ type: "text", text }` / `{ type: "local_image", path }`.

## 3. Thread persistence / resume across processes
- Thread state stored under `~/.codex/sessions`. `resumeThread(threadId)` reconstructs the conversation.
- Persist `thread.id` externally (for bb-huge: in `.bb-hunt-progress` / portal) to resume a hunt.

## 4. Structured output
- `outputSchema` (thread option) or `format` — JSON schema constrains the response. Uses a
  StructuredOutput tool; failed validation retries (default 2). Good for machine-readable
  specialist handoffs.

## 5. Sandbox / approval (autonomy safety)
Python `Sandbox` presets (to `thread_start()` or `run()`):
- `Sandbox.read_only` — read-only FS
- `Sandbox.workspace_write` — read all, write inside workspace (sensible autonomous default)
- `Sandbox.full_access` — unrestricted (isolated envs only)
TS equivalent via `config`/`configOverrides` (TOML) and CLI exec policy.

## 6. Tools / MCP
- Codex integrates with **MCP** for tool use → our `mcp_server.py` is reachable the same way.
- CLI counterpart `codex exec` supports `--output-schema`, JSONL streaming, resume — useful for
  batch/CI-style runs (see local `codex-sdk` skill for `codex exec` automation patterns).

## bb-huge fit
- Map: **thread ↔ hunt continuity**, `thread.id` stored per program.
- `runStreamed` events → live progress; `Turn.items` → structured trail.
- `outputSchema` → typed specialist handoffs (matches `.claude/rules/handoffs.md`).
- `Sandbox.workspace_write` = the autonomous default; `full_access` only in a container.
- Multi-agent orchestration (lead + specialists) is NOT first-class like Claude's `agents`
  param — you compose it yourself (multiple threads / OpenAI Agents SDK handoffs). See local
  `codex-sdk` + `openai-agents-sdk` skills.

## Gotchas
- Python API names are snake_case (`thread_start`, `final_response`) vs TS camelCase.
- No built-in subagent isolation — orchestration is manual; heavier lift than Claude SDK for our lead/specialist model.
- `skipGitRepoCheck` needed when running outside a git repo.
