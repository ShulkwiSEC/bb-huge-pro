# Community agents (downloaded, MIT-licensed) — reference bundle

Real-world bug-bounty/pentest subagents pulled from upstream, kept here as
**reference + concrete tool knowledge** for our hand-written `.opencode/agents/*-hunter.md`
specialists. These are the "downloaded agents" that carry hands-on tool invocations
(ffuf, gobuster, feroxbuster, sqlmap, nuclei, dalfox, wpscan, …).

They are NOT registered as bb-huge coordinators (not in `coordinators.json`) — our own
`*-hunter` agents own the bb-huge contract (scope guard, `bb_*` MCP tools, handoff,
no-lifecycle-mutation). Read these for tool commands, flags, OPSEC tagging, and evidence
patterns; our agents cite the distilled arsenal in `../tool-arsenal.md`.

## Provenance & license
- `pentest-ai-agents/` — from **0xSteph/pentest-ai-agents** (MIT, LICENSE included). Web-relevant subset.
- `voltagent/` — from **VoltAgent/awesome-claude-code-subagents**, `04-quality-security` (MIT, LICENSE included).

Blueprint-only sources NOT copied (no redistribution license): H-mmer/pentest-agents,
Gabson0x/bountyforge — mirrored as design only in `memory/research/bb-hunting-agent-roster.md`.
