# Focused worker module

Use workers for independent tasks with distinct scope, evidence, and expected results. Claim each
Portal work item before dispatch and use its claim lease as the authority. Assemble each handoff
with `bb-context assemble`, an explicit token budget, the exact objective, scope constraints, and
only the Portal/Memory excerpts the task requires.

Workers return a concise result with Portal IDs, evidence references, exact replay steps, confidence,
blockers, and a recommended next action. The lead verifies returned evidence against the Portal,
integrates validated results into Portal and Memory when reusable, then updates `PROGRESS.md`.
Keep file outputs task-scoped and disjoint; the Current Work State has one lead owner. Do not create
worker-specific continuity files, refs, task ledgers, or state histories.
