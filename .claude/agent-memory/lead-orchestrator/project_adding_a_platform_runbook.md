---
name: project_adding_a_platform_runbook
description: Where the end-to-end runbook for onboarding a new bug bounty platform lives
metadata: 
  node_type: memory
  type: reference
  originSessionId: a5dd4460-a259-4ed7-ad2e-737cd266b354
  modified: 2026-09-14T13:13:59.722Z
---

Adding a bug bounty platform (report style + MCP/tooling + platform-aware workspace
generator + existing-workspace migration + validation) has a full runbook at
`documentations/system/17-adding-a-platform.md`, with a graph-indexed summary at
`memory/playbooks/adding-a-platform.md` and the reporting-rules concept in
`documentations/system/15-platform-reporting.md`.

Load-bearing steps that are easy to miss: register the platform in `PLATFORMS`
(`app/models.py`); update `platform_report_guidance()` in BOTH `app/workspaces.py`
and `.claude/skills/bb-huge/scripts/bb-init-workspace.py`; wire the MCP via
`scripts/run_platform_mcp.py` + `scripts/setup_platform_mcps.sh` enabled across
`.mcp.json`/`.opencode/opencode.json`/codex generator; then migrate existing
workspaces (rewrite CLAUDE.md + AGENTS.md only, never `--force`).

Gotchas: community MCPs need `mcp<2` or their `uv.lock`; `.mcp.json` + `.codex/skills/`
are gitignored; HackerOne MCP is Docker. See [[project_workspace_sync_cli]] and
[[tool_init_workspace_env]].
