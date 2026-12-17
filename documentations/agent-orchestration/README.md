---
title: "Agent orchestration"
tags:
  - Harness
  - Multi-Agent
  - Architecture
---

# Agent orchestration

The interactive provider session owns reasoning. Durable facts and resumable work live outside the
chat, in their correct source of truth:

| Information | Durable owner |
|---|---|
| Programs, findings, observations, evidence, identities, claims | Portal |
| Reusable techniques, lessons, stack behavior | Memory vault |
| Current objective and next action | `PROGRESS.md` |
| Temporary task packet | `bb-context assemble` output |

`PROGRESS.md` is a concise human-readable snapshot with the current goal, completed work,
important decisions, open questions, blockers, next action, and critical references. It is not a
transcript, event log, detailed reasoning trace, or alternate store for Portal records.

## Task dispatch

1. Read Current Work State and the relevant Portal record.
2. Confirm scope, program policy, existing claims, and evidence.
3. Claim queued Portal work before dispatch. Portal lease state is authoritative.
4. Retrieve only the Portal and Memory material needed for the assigned task.
5. Build a bounded packet:

   ```bash
   ./bb-context assemble --task "<exact objective or next action>" \
     --token-budget 4000 \
     --source portal:<record-ref>=<retrieved-excerpt.md> \
     --source memory:<note-ref>=<retrieved-excerpt.md>
   ```

6. Dispatch one primary owner with exact scope, identity label when needed, evidence references,
   expected proof, and a concise output contract.
7. Verify returned evidence against the Portal. The lead integrates validated results into Portal,
   Memory when reusable, and Current Work State.

Workers focus on their assigned task and return results. Portal claims coordinate task ownership;
workers do not create private state files or distributed continuity machinery. Keep artifact outputs
task-scoped and disjoint, and leave the shared Current Work State lead-owned.

## Context assembly

The context assembler includes the current task and complete Current Work State, then processes only
the source files explicitly selected by the lead. It deduplicates paragraphs, filters those with no
meaningful lexical overlap, ranks the rest against the task and work state, and includes them while
they fit an explicit approximate token budget. It fails if the task plus Current Work State already
exceeds that budget. The tool does not fetch data, infer scope, authorize testing, or mutate the
Portal. Use Portal/MCP and Memory/Graphify for retrieval, then assemble.

When a source is decision-critical, keep its excerpt concise enough to fit or raise the budget below
the model's true context limit. The output packet is reviewable and can be handed to a fresh provider
session without a chat transcript.

## Resume, compaction, and yield

At session start, read `PROGRESS.md`, verify its next action against current Portal state, and
retrieve the relevant Memory slice. When context becomes noisy or a provider turn ends:

1. Store new structured facts and evidence in Portal.
2. Store only reusable knowledge in Memory.
3. Update Current Work State with the smallest useful summary of current work and next action.
4. Start a fresh session from that file and newly retrieved task-specific sources.

Preserve an attempt only when it produced a reusable lesson or materially changes what should
happen next. Discard duplicate information, raw tool output, irrelevant results, and detailed
reasoning history.

Native provider Goal mode may continue a long-running objective across turns. It does not replace
Current Work State or introduce another persistence model. A provider turn can end while the
mission remains active; the next session resumes from the state file and authoritative Portal
records.

## Safety and ownership

- Scope, policy, authorization, and operator approval gates apply to every worker.
- Only the matching claim owner renews or releases a Portal work claim.
- Specialists return evidence and do not take over finding lifecycle or external submission unless
  the assigned role explicitly owns that operation.
- External submission, contact, and disclosure remain operator-gated.
- Current Work State stores references, not secrets or broad credentials.
