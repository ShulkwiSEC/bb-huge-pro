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

1. **Max 3 parallel workers.** More than 3 overwhelms the lead's review capacity.
2. **Independent items only.** Each worker must have its own isolated work item.
3. **No shared state.** Workers must not modify the same portal records.
4. **Lead reviews all.** No worker output is accepted without lead review.
5. **Fail-fast on scope violation.** If one worker hits scope, all related workers pause.

## Dispatch Pattern

```
Lead:
  1. Pull 3 independent items from queue
  2. Claim all 3 (bb_claim_work_item × 3)
  3. Dispatch 3 specialists via Task tool (parallel)
  4. Wait for all 3 to return
  5. Review each handoff independently
  6. On success: promote/reject. On failure: release + note blocker.
```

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
- Not modify portal records that another worker reads
- Store evidence in separate directories under `programs/<slug>/recon/`

## Failure Handling

If any parallel worker fails:
1. Record the blocker immediately
2. Release the failed claim (`bb_release_work_item`)
3. Continue reviewing remaining workers
4. Rotate the failed item to a new specialist or new target
5. Do NOT abort the entire batch for one failure
