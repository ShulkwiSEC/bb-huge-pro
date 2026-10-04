# Current work and context assembly

`PROGRESS.md` is the only editable execution state. It is a compact, human-readable snapshot,
not a transcript or event log. Keep only the current goal, completed work, important decisions,
open questions, blockers, next action, and critical references. Preserve an attempt only when it
changed future execution or produced a reusable lesson; reusable lessons go in Memory.

At resume, read `PROGRESS.md`, verify the next action against current Portal records, then
retrieve only the specific Portal and Memory material that action needs. Before a delegated task,
assemble its bounded packet:

```bash
./bb-context assemble --task "<exact objective or next action>" --token-budget 4000 \
  --source portal:<record-ref>=<retrieved-excerpt.md> \
  --source memory:<note-ref>=<retrieved-excerpt.md>
```

The assembler includes the complete current work state, ranks and deduplicates explicitly retrieved
source paragraphs using the exact task, filters unrelated material, and selects relevant sentences
when a paragraph will not fit. It rejects an underspecified task or a budget too small for the
required state. Verify source freshness against current Portal records before retrieval. Token
counts are estimates; keep the budget below the selected model's actual context limit. It does not
fetch records, infer freshness, or authorize actions. Retrieve from Portal API/MCP and Memory/Graphify first.

When the session becomes noisy or is handed off, write a concise replacement `PROGRESS.md`,
extract reusable knowledge to Memory, and start a fresh session from that state plus newly retrieved
relevant sources. Do not preserve chat history, raw tool output, or a detailed reasoning trail.

## Handoff packet

Use `bb-context assemble` and include only the task, relevant Portal/Memory excerpts, scope
constraints, critical evidence references, user constraints, blocker, and expected result. The lead
integrates validated worker results into the Portal, Memory when reusable, and `PROGRESS.md`.
