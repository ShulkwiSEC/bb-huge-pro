---
title: "bb-huge system documentation"
tags:
  - Architecture
  - Reference
---

# bb-huge system documentation

bb-huge is the shared portal, REST API, MCP server, workflow library, and memory
vault used from normal interactive OpenCode sessions. The
provider harnesses expose the same agents, skills, rules, and tools; bb-huge does
not launch or manage provider SDK sessions.

## Read in this order

1. [Architecture](01-architecture.md)
2. [Lifecycles](02-lifecycles.md)
3. [Workflows](03-workflows.md)
4. [Components](04-components.md)
5. [Memory](05-memory.md)
6. [Development lifecycle](08-development-lifecycle.md)
7. [Deployment](09-deployment.md)
8. [Upgrading](10-upgrading.md)
9. [Debugging](11-debugging.md)
10. [Troubleshooting](12-troubleshooting.md)
11. [UX and interfaces](14-ux-and-interfaces.md)
12. [Platform-specific reporting](15-platform-reporting.md)
13. [Finding HTML report export](16-report-export.md)
14. [Adding a bug bounty platform (runbook)](17-adding-a-platform.md)
15. [Pre-submission vulnerability evaluation](../vulnerability-evaluation/README.md) *(planned)*
16. [Training & evaluation gym](18-training-gym.md)
17. [Recon engine (deterministic, resumable pipeline)](20-recon-engine.md)
18. [OpenCode-only persona roster](21-opencode-persona-roster.md)
19. [Roster, brief tooling, and new hunting agents](23-roster-and-brief-tooling.md)
20. [Tool-driven lanes (policy-gated offensive tooling)](24-tool-driven-lanes.md)

For resuming a hunt in a fresh interactive provider session, use
[`interactive-session-resume.md`](https://github.com/ShulkwiSEC/bb-huge-pro/blob/main/.opencode/skills/bb-huge/references/interactive-session-resume.md).

## Source of truth

- Portal records hold shared operational state.
- `memory/` holds durable reusable knowledge.
- `.opencode/` is the canonical provider harness. opencode gets generated native
  roles, rules, and skills; OpenCode gets least-privilege subagents and rules
  while discovering canonical skills directly from `.opencode/skills`.
- Program workspaces hold target-specific evidence and progress notes.

Run `python3 scripts/harness_eval.py` for the 14-case offline behavior and
safety check. It writes machine-readable JSON and a concise Markdown summary
under `artifacts/harness-eval/`; live provider comparisons are never automatic.
