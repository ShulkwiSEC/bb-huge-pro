# How It Works

```
Your AI agent  --MCP-->  bb-huge MCP server  --REST-->  Portal
                                                         |-- programs, findings, evidence, identities, claims
                                                         |-- Memory vault + knowledge graph
                                                         `-- Recon engine (24 stages) --reads--> program rules
```

- **The agent** is yours: OpenCode, Claude Code, Codex, anything that speaks MCP.
- **The MCP server** exposes 100+ `bb_*` tools. It has no business logic; it calls the portal.
- **The portal** (Flask + SQLite) owns all shared state: programs, findings, observations, evidence, identities and
  work claims.
- **The memory vault** keeps durable lessons and a knowledge graph, so a new session does not start from zero.
- **The recon engine** runs deterministic stages with no AI in the loop, writes leads, and never creates findings.

Agents coordinate through **claims**: a task is claimed in the portal before it is dispatched, so two agents never
duplicate work. The orchestrator **never hunts**; it plans and checks. See
[The referee](https://github.com/ShulkwiSEC/bb-huge-pro/blob/main/documentations/referee.md).

Deeper: [Architecture](https://github.com/ShulkwiSEC/bb-huge-pro/blob/main/documentations/system/01-architecture.md).
