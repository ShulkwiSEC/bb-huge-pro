# Focused team work

Use workers for independent tasks with disjoint scope and expected evidence. Portal work claims are
the coordination authority. A task has one primary owner; helpers return results to the lead.

Before dispatch:

1. Read `PROGRESS.md`, verify current Portal state, and choose independent task keys.
2. Claim each Portal item atomically before dispatch; a conflict means another worker owns it.
3. Retrieve only the relevant Portal and Memory information for each task.
4. Build each handoff with `bb-context assemble`, a precise task and explicit token budget.
5. Keep worker file outputs disjoint. The lead alone updates `PROGRESS.md` and integrates
   validated evidence and reusable knowledge.

Workers return task key, concise result, Portal/evidence references, confidence, blocker, and one
recommended next action. They do not claim sibling work, release another owner's claim, mutate
finding lifecycle, contact platforms, or submit reports. The lead verifies every result against the
Portal and renews/releases claims using the original owner.

Dispatch independent tasks as a concurrent batch: start each worker without waiting for sibling
workers to finish, then collect and review the batch together. Keep parallelism limited to
independent items the lead can review. Use ordinary task-scoped output paths when a worker must
create an artifact; do not create private continuity stores, worker refs, task ledgers, special
staging indexes, or distributed mission state.
