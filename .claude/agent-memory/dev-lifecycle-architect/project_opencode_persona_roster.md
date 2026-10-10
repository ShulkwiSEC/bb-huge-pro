---
name: project-opencode-persona-roster
description: OpenCode-only persona roster (explorer/librarian/oracle/designer/fixer/observer) adapted from oh-my-opencode-slim, added 2026-10-10; vendor/oh-my-opencode-slim/ + documentations/system/21-opencode-persona-roster.md have the full writeup.
metadata:
  type: project
---

Added six OpenCode-only subagents under `.opencode/agent/*.md` (singular
dir — see [[reference_opencode_agent_singular_discovery_dir]]), adapted from
`oh-my-opencode-slim` (MIT, commit `43791019a2618566ac904776178b93b1e173e2c7`),
re-skinned toward security engineering. Not added to `.claude/` or `.codex/`
— generic dev-support roles with no bug-bounty function, matches the
existing system-build-agent exclusion precedent
([[project_system_build_agents]] in lead-orchestrator's memory).

Judgment calls worth remembering if this roster grows:
- **designer** was narrowed to advisory-only, read-only (recommends PoC
  evidence-table layout per `.opencode/rules/report-images.md`; never writes
  a report) specifically because `.claude/rules/reporting.md` hard-gates
  report writing to `report-writer` alone — a write-capable designer would
  violate that boundary.
- The upstream **council/orchestrator** multi-model-consensus pattern was
  deliberately NOT ported — `.opencode/rules/brainstorm-poll.md`'s
  3-perspective poll already covers the same need, and bb-huge already owns
  orchestration end to end.

Full writeup, vendoring rationale, and verification steps:
`documentations/system/21-opencode-persona-roster.md` and
`vendor/oh-my-opencode-slim/VENDOR.md`.
