---
name: no-hypothesis-observation-tools
description: report-writer's MCP toolset has no hypothesis/observation mutation tools — only finding-level tools (bb_update_finding, bb_add_note, bb_create_draft, etc).
metadata:
  type: project
---

The report-writer agent's available MCP tools cover findings only: `bb_get_finding`,
`bb_update_finding`, `bb_update_status`, `bb_add_note`, `bb_create_draft`,
`bb_list_drafts`, `bb_delete_finding`, `bb_check_existing_work`,
`bb_attach_http_pair`, plus program/session/context read tools. There is no
`bb_update_hypothesis` or `bb_update_observation` equivalent in this agent's
tool list.

**Why:** hit this while asked to set a hypothesis's status to `promoted` after
merging its evidence into finding #1 (NourNet program, hypothesis id=5,
2026-08-28). Could read the hypothesis via `bb_get_program_brief`'s
`open_hypotheses` list, but had no tool to write to it.

**How to apply:** when a task asks report-writer to mutate a hypothesis or
observation record (not a finding), do the finding-side work, then explicitly
flag the hypothesis/observation mutation as outstanding in both the finding
note and the handoff back to whoever dispatched the task (lead orchestrator
owns hypothesis/observation lifecycle per `.claude/rules/orchestration.md`).
Don't silently skip it or assume it happened.
