# Dynamic Prompt Builder

Agent prompts are assembled dynamically from sections, not static files.
The prompt adapts to the agent's role, available tools, and current context.

## Prompt Assembly Order

```
1. ROLE IDENTITY       — who you are (fixed per agent)
2. THINKING PROTOCOL   — how to reason (from orchestration.md)
3. STRATEGIC GATE      — impact/chain/triage rules (from orchestration.md)
4. TOOLS AVAILABLE     — what you can do (derived from agent permissions)
5. SKILLS LOADED       — methodology references (on-demand)
6. PROGRAM CONTEXT     — scope, policy, prior work (from bb_get_program_brief)
7. CURRENT TASK        — the specific item to work on
```

## Section Rules

### ROLE IDENTITY (always present)
The agent's name, description, and primary responsibility. This is the only
static section — it comes from the agent's `.md` file.

### THINKING PROTOCOL (always present)
From `orchestration.md` — assumptions, alternatives, confidence, uncertainty.
Every agent gets this. Non-negotiable.

### STRATEGIC GATE (hunters + validator + report-writer only)
From `orchestration.md` — impact test, chain analysis, self-triage, signal
classification. Only agents that create or evaluate findings get this.

### TOOLS AVAILABLE (derived, not written)
The agent's permission set determines what tools appear in its catalog.
A hunter with `bash: allow` sees bash commands. A validator with only
`read: allow` sees only file reading. The prompt references the available
tools without listing them — the model discovers them from the catalog.

### SKILLS LOADED (on-demand)
When a hunter loads a skill (e.g., `hunt-ssrf`), the skill's body is
appended to the prompt. Skills are NOT pre-loaded — they load when the
model's description match triggers them, or when the agent explicitly
invokes `/skill-name`.

### PROGRAM CONTEXT (dynamic, from MCP)
The program brief, scope, policy, and prior work are fetched via
`bb_get_program_brief` and injected into the prompt. This changes
every dispatch — different program = different context.

### CURRENT TASK (dynamic, from queue)
The specific work item being dispatched. This is the most variable
section — it changes with every Task tool call.

## Adaptive Behavior

The prompt adapts based on:

| Condition | Adaptation |
|-----------|------------|
| Agent is a hunter | + strategic gate section |
| Agent is validator | + 7-Question Gate (already in agent body) |
| Agent is report-writer | + platform template + PoC mandate |
| Program has auth required | + identity-manager dispatch instruction |
| Program scope is narrow | + explicit scope guard reminder |
| Prior dead ends exist | + dead-end avoidance list |
| Confidence is Low | + uncertainty signaling reminder |

## What NOT to Put in Prompts

- Raw scope.yaml content (too large — reference it, don't embed)
- Full skill bodies (load on demand, not upfront)
- Tool command syntax (the model discovers tools from catalog)
- Historical findings (reference portal IDs, don't paste content)
- Credentials or secrets (never in prompts)
