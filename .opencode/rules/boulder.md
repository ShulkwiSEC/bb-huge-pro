# Boulder Work Tracking — Goal State Machine

A Boulder is a tracked goal with binding success criteria. It persists across
sessions and provides the lead with continuity for multi-session missions.

## Boulder States

```
[CREATED] → [ACTIVE] → [COMPLETED]
    ↓           ↓       ↓
 [BLOCKED]  [AWAITING_INPUT]
    ↓           ↓
 [RELEASED] → [ACTIVE] (reassigned)
                ↓
           [ABANDONED]
```

- **CREATED**: Goal defined, not yet started
- **ACTIVE**: Work in progress, claimed by a specialist
- **BLOCKED**: Cannot proceed — needs operator input or different approach
- **AWAITING_INPUT**: every executable branch needs a recorded operator answer
- **COMPLETED**: Success criteria met
- **ABANDONED**: Goal no longer achievable or worth pursuing
- **RELEASED**: Claim released for reassignment

## Boulder Structure

```json
{
  "id": "boulder-<program>-<date>",
  "program_id": 1,
  "title": "Find high/critical on target.com",
  "success_criteria": [
    "At least 1 confirmed finding with standalone impact",
    "No open observations without chain analysis"
  ],
  "state": "active",
  "claimed_by": "opencode",
  "created_at": "2026-09-12T15:00:00Z",
  "updated_at": "2026-09-12T16:30:00Z",
  "items_processed": 5,
  "items_remaining": 12,
  "blockers": [],
  "notes": ["Tried SSRF on 3 endpoints — all dead ends. Rotating to IDOR."]
}
```

## Boulder Lifecycle

### At Session Start
1. Check for active boulders in the program
2. If active: resume from last checkpoint
3. If none: create a new boulder from the operator's objective

### During Work
- Update `items_processed` and `items_remaining` after each queue item
- Add notes when hitting dead ends or discovering new paths
- Transition to `BLOCKED` when only operator input can unblock
- Keep the mission `ACTIVE` when one branch blocks; use `AWAITING_INPUT` only
  when every safe executable branch needs operator input

### At Session End
- Checkpoint boulder state to portal (bb_add_note)
- If items_remaining > 0: keep boulder ACTIVE
- If items_remaining = 0: evaluate success criteria → COMPLETED or ABANDONED

### On Completion
- Verify all success criteria are met
- Transition to COMPLETED
- Report results to operator via bb_ask_operator

## Boulder vs Queue Items

| Concept | Scope | Lifetime |
|---------|-------|----------|
| **Boulder** | Goal-level ("find high/critical") | Multi-session |
| **Work Item** | Task-level ("test this endpoint") | Single dispatch |

A boulder owns multiple work items. Work items are created and consumed
within a boulder's lifecycle.

## Persistence

Boulder state is stored:
- In the program's continuity files (`programs/<slug>/notes.md`)
- In the portal via `bb_add_note` on the boulder's finding/observation
- In memory via `graphify query` for cross-session retrieval
