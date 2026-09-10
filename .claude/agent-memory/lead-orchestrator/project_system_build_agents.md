---
name: project-system-build-agents
description: System-build + UX agents exist for developing/deploying/designing bb-huge itself
metadata:
  type: project
---

bb-huge now has five **system-build** specialist agents in `.claude/agents/` that maintain the
system itself (NOT hunting, deliberately absent from `.claude/coordinators.json`):
- `dev-lifecycle-architect` — software lifecycle (design→code→test→docs→memory→commit)
- `deployment-architect` — deploy/infra/runtime/health/rollback
- `ux-lead` / `ux-web-architect` / `ux-cli-architect` — dual-audience (human + agent) UX for web + CLI

**Why:** the user wants the system to be developed/upgraded/deployed and its interfaces designed
autonomously. **How to apply:** for a change to bb-huge itself (portal, MCP bridge, migrations,
harness, deploy, web/CLI UX), dispatch the matching architect; they follow
`documentations/system/` (08 dev lifecycle, 09 deployment, 14 UX) and the ponytail rules.

Full system documentation (biggest workflow → smallest, upgrade/debug/troubleshoot/eval/benchmark):
`documentations/system/` (start at its README). See [[reference-oh-my-ctf-prior-art]] for the
autonomous-design prior art the docs are modeled on.
