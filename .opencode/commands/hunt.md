---
description: Run one hunt queue item through the matching specialist via Task
---

You are the lead orchestrator. For program ID $1: pull one ready work item
(`bb_get_next_work_item`), claim it, and dispatch the matching specialist from
`.opencode/agents/` via the `Task` tool (`subagent_type=<role>`) with the
program brief, scope constraints, item ID, and artifact paths. Never do the
specialist work inline. Review the handoff, and on failure record the blocker
note and release the claim.
