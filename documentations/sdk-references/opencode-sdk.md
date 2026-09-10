# OpenCode SDK — reference

Sources (gathered 2026-09-10):
- SDK overview: https://opencode.ai/docs/sdk/
- Agents: https://opencode.ai/docs/agents/
- Package: `@opencode-ai/sdk` (TypeScript/JavaScript **only**)
- Related: /docs/server/, /docs/plugins/, /docs/mcp-servers/

> A type-safe JS client for an **opencode server** (client/server model). TS-only, so it can't
> host the Python side of bb-huge, but it can drive the same `mcp_server.py` over MCP. 75+ LLM
> providers, so it could run bb-huge on non-Anthropic models.

---

## 1. Server/client model
```javascript
import { createOpencode, createOpencodeClient } from "@opencode-ai/sdk";
// Full mode: start server + client together
const { client } = await createOpencode();
// Client-only: attach to a running server
const client = createOpencodeClient({ baseUrl: "http://localhost:4096" });
```
Config inline or from `opencode.json`.

## 2. Sessions (unit of continuity)
```javascript
const session = await client.session.create({ body: { title: "hunt: <program>" } });
const result = await client.session.prompt({
  path: { id: session.id },
  body: {
    model: { providerID: "anthropic", modelID: "claude-3-5-sonnet-20241022" },
    parts: [{ type: "text", text: "..." }],
  },
});
```
Session methods: `list`, `create`, `get`, `children` (subsession tree), `delete`, `update`,
`prompt`, `command`, `shell`, `abort`, `share`/`unshare`, `revert`/`unrevert` (undo/redo),
`summarize` (compaction).
- `noReply: true` injects context without a model turn (plugin/system-prompt use).
- **Structured output**: `format: { type: "json_schema", schema: {...} }` (StructuredOutput tool; retries default 2).

## 3. Streaming
```javascript
const events = await client.event.subscribe();
for await (const event of events.stream) { /* event.type, event.properties */ }
```

## 4. Agents (primary + subagents)
Docs: /docs/agents/
- **Primary** agents (Build = all tools, Plan = restricted) you drive directly; **subagents**
  (General, Explore, Scout) are invoked by a primary via the **Task tool** or `@mention`.
- Defined in `opencode.json` under `agent`, or markdown in `~/.config/opencode/agents/` or `.opencode/agents/`.
```json
{ "agent": { "recon": {
  "description": "...", "mode": "primary|subagent|all",
  "model": "provider/model-id", "prompt": "{file:./recon.md}",
  "temperature": 0.1, "steps": 5,
  "permission": { "edit": "deny", "bash": { "*": "ask", "git status *": "allow" } }
}}}
```
- `steps` caps agentic actions before the agent is forced to respond text-only (autonomy bound).
- Subagents inherit the invoking primary's model unless overridden. `permission.task` controls which subagents a primary may invoke.

## 5. Permissions (autonomy safety)
Per-agent keys: `read, edit, glob, grep, list, bash, task, external_directory, webfetch,
websearch, lsp, skill` → each `allow|ask|deny`, with glob patterns for fine control.

## 6. Other useful APIs
- Files/search: `find.text|files|symbols`, `file.read|status`.
- TUI control, `config.get|providers`, `app.agents` (discovery), `auth.set`, `project.list|current`.

## bb-huge fit
- **session ↔ hunt continuity**; `session.children` mirrors lead→specialist trees; `session.summarize` = manual compaction checkpoint.
- Drives `mcp_server.py` via MCP (/docs/mcp-servers/), same as the others.
- `steps` + per-agent `permission` globs = a clean way to enforce our scope guard.
- Multi-provider: the option if we ever want bb-huge on a non-Claude model.

## Gotchas
- **TS-only** — no Python; can't host bb-huge's Flask/portal side, only orchestrate over HTTP/MCP.
- Requires a running opencode server process (manage its lifecycle).
- Smaller/younger ecosystem than the other two; API generated from server OpenAPI (verify against installed version).
