# Team Mode — Parallel Specialist Coordination

When multiple independent findings need processing, the lead can dispatch
specialists in parallel instead of sequentially. This is the exception,
not the default.

## When to Use Team Mode

- Multiple independent observations need validation simultaneously
- A program has 5+ pending findings that need triage
- Recon + hunting can proceed on different assets in parallel
- Chain-building needs to test multiple B candidates against the same A

## When NOT to Use Team Mode

- The items depend on each other (sequential chain)
- Only 1-2 items (overhead > benefit)
- The program scope is ambiguous (need lead reasoning first)
- Operator approval is pending

## Parallel Dispatch Rules

The lead records active and completed task keys in aggregate `.bb-continuity/HEAD`.
Program claims remain authoritative in the portal; development-only task refs
use `.bb-continuity/refs/tasks/`. Never create a filesystem claim that competes
with a portal claim.

For simultaneous filesystem writers, keep the canonical program directory as the lead/integration
worktree and create one isolated worker per task:

```bash
./bb-continuity swarm create --task-key <program:kind:id> --owner <provider/session-id>
```

This requires a clean workspace and an operator-authorized baseline Git commit. It creates a unique
branch, sibling worktree, task ref, private staging index, and worker continuity ref. Run the
provider from the returned directory. Workers checkpoint `refs/workers/<id>`; only the lead advances
`HEAD`. After an authorized worker commit, run `./bb-continuity swarm finish --owner
<provider/session-id>` and hand its output to the lead.

1. **Max 3 parallel workers.** More than 3 overwhelms the lead's review capacity.
2. **Independent items only.** Each worker must have its own isolated work item.
3. **One owner per task key.** The task key is `<program_id>:<kind>:<record_id>`.
   Claim it atomically before dispatch; a 409 means another worker owns it.
4. **Disjoint mutations.** Workers must not modify the same portal records or
   artifact paths. Read-only overlap is allowed.
   Filesystem-writing workers require separate swarm worktrees.
5. **Lease while active.** Re-call `bb_claim_work_item` with the same stable
   `claimed_by` after each meaningful result and before 30 minutes elapse. This
   renews `claimed_at`; only that owner may release the claim.
6. **Lead reviews all.** No worker output is accepted without lead review.
7. **Fail-fast on scope violation.** If one worker hits scope, all related workers pause.

## Dispatch Pattern

```
Lead:
  1. Fetch one candidate and claim it immediately
  2. Repeat fetch → claim until 3 independent task keys are owned or none remain
  3. Record owner, task key, claim time, and artifact path in continuity
  4. Dispatch the owned items together via the provider's native subagent tool
  5. Keep unrelated local coordination work moving while workers run
  6. Review each handoff independently and checkpoint each completed task key
  7. On failure: record blocker, then release with the same claimed_by value
```

Never fetch a whole batch before claiming: `next` may return the same item until
its claim commits. Never dispatch the same hypothesis to several workers unless
their prompts name distinct, non-mutating falsification branches and only the
primary owner may change the record.

## Coordination Protocol

Workers do NOT communicate with each other. All coordination goes through
the lead:

```
Worker A → Lead: "Confirmed IDOR on /api/users/{id}"
Worker B → Lead: "Confirmed XSS on /profile bio"
Lead: Reviews both, promotes both, rotates to next batch
```

## Evidence Isolation

Each parallel worker must:
- Use its own work tree / file paths
- Keep `.bb-worktree.json` unchanged; it binds the owner, task, branch, base commit, canonical
  workspace, and worker continuity ref.
- Not modify portal records that another worker reads
- Store evidence in separate directories under `programs/<slug>/recon/`

## Failure Handling

If any parallel worker fails:
1. Record the blocker immediately
2. Release the failed claim (`bb_release_work_item`)
3. Continue reviewing remaining workers
4. Rotate the failed item to a new specialist or new target
5. Do NOT abort the entire batch for one failure

## Integration gate

The lead reviews `base_commit..head_commit`, changed paths, scope, evidence, and tests before a
native Git merge. A ready task is not integrated merely because its branch committed. Git conflicts
pause only that task. After integration, record the completed task in aggregate `HEAD`, then remove
the worktree with native `git worktree remove`; never recursively delete a metadata-derived path.
