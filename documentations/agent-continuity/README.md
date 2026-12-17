---
title: "Current Work State and context assembly"
tags:
  - Harness
  - Memory
  - Multi-Agent
---

# Current Work State and context assembly

Status: target architecture implemented as a compact state file plus bounded context assembler.

## Purpose and source of truth

The system preserves the ability to continue work, not the conversation that led there.

| Layer | Owns |
|---|---|
| Portal | Project facts, findings, evidence, identities, and work claims |
| Memory | Reusable knowledge and lessons across tasks |
| `PROGRESS.md` | One compact, human-readable current execution state |
| Context assembler | A task-scoped packet from current state and explicitly retrieved sources |

The chat transcript is not durable truth. Native provider Goal/continuation features may keep a
live mission running, but they do not become a second persistence system.

## Current Work State

There is one file at the repository root for development work and one in each program workspace.
It has only these sections:

```markdown
# Current Work State
## Current goal
## Completed work
## Important decisions
## Open questions
## Blockers
## Next action
## Critical references
```

Keep it concise enough to inspect at a glance. Update it when material state changes and before
compaction, handoff, or yield. Preserve attempts only when they produced a reusable lesson or change
future execution; put reusable knowledge in Memory. Portal owns detailed findings, evidence, and
claims. The lead alone updates the shared work state after validating worker results.

New program workspaces create the file. Existing `.bb-hunt-progress` content can seed it during
migration; attempt JSONL, checkpoint lineage, and worker cursors are not retained.

## Context assembly

Before a meaningful delegated task, the lead:

1. Reads Current Work State and identifies the exact objective/next action.
2. Retrieves only needed records through Portal/MCP and relevant notes through Memory/Graphify.
3. Saves only the selected excerpts in readable source files.
4. Runs `bb-context assemble` with an explicit approximate token budget.

Example:

```bash
./bb-context assemble --task "Verify tenant authorization on invoice retrieval" \
  --token-budget 4000 \
  --source portal:program/42/endpoint/91=/tmp/endpoint-91.md \
  --source memory:authorization-boundary=/tmp/authorization-boundary.md
```

The assembler always includes the task and full Current Work State. It ranks and deduplicates
explicitly supplied source paragraphs using terms from the exact task, filters unrelated material,
and adds relevant paragraphs while they fit. If a relevant paragraph is too large, it selects
relevant sentences that fit as an extractive excerpt. It rejects tasks without enough informative
terms and fails if the task and required work state exceed the budget. Token counts are
provider-neutral estimates; callers must budget below the model's real limit. The caller verifies
source freshness against current Portal records before retrieval; the assembler does not infer
freshness. It does not fetch, paraphrase with an LLM, authorize, or mutate Portal data.

The operator can inspect the output as a self-contained handoff. A fresh session receives that
packet, then fetches any referenced Portal record or Memory note it actually needs.

## Compaction and recovery

When context is noisy or near its limit:

1. Persist structured facts/evidence to Portal.
2. Save reusable lessons to Memory and rebuild Graphify when notes change.
3. Replace `PROGRESS.md` with current goal, completed work, decisions, unknowns, blockers, next
   action, and critical references.
4. Start fresh from Current Work State plus task-specific Portal/Memory retrieval and assemble a
   bounded packet.

No automatic transcript summary or raw tool-output archive is created.

## Multi-agent work

Portal claim leases remain authoritative for task ownership. Workers receive separate, bounded
handoffs and return concise evidence references/results. The lead validates each handoff and
integrates it into Portal, Memory when reusable, and Current Work State. Keep artifact paths
task-scoped and disjoint. The architecture has no continuity refs, distributed state ledger,
worker-specific current-state files, or special worktree/staging protocol.

## Migration and files

The migration command reads existing immutable checkpoints or `.bb-hunt-progress`, extracts only
the current goal, selected decisions/questions/blockers, next action, completed-work summaries, and
safe references, then removes the obsolete runtime continuity state after successful conversion.
It intentionally drops detailed attempts and chat-like history.

Active implementation:

- `app/workspaces.py`: creates and migrates workspace Current Work State.
- `app/services/context_assembly.py`: deterministic filtering, ranking, deduplication, and budget.
- `scripts/bb-context`: CLI used from repository and program workspaces.
- `scripts/migrate_progress.py`: one-time conversion/removal of legacy runtime state.
- `app/workspace_context/CONTINUITY.md`: provider-neutral operating contract (shared, not any one harness's own).
