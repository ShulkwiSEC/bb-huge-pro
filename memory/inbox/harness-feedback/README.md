# Harness feedback reports

One file per root cause: `YYYY-MM-DD-<short-slug>.md`. Search before creating.

```markdown
---
title: <short issue or feature name>
status: proposed
provider: <claude|codex|opencode|all>
reported: YYYY-MM-DD
inbox_id: <id or none>
---

# <title>

## Goal
<Durable, testable harness improvement objective.>

## Impact
<What work becomes wrong, slow, lost, or unsafe.>

## Reproduction and evidence
1. <Minimal reproduction>
2. <Expected behavior>
3. <Actual behavior>

## Proposed change
<Smallest root-cause fix and likely files.>

## Acceptance checks
- [ ] <Runnable or inspectable proof>
- [ ] Claude, Codex, and OpenCode parity verified when applicable

## Progress
- YYYY-MM-DD: Report created. Next: operator review.
```

Valid statuses: `proposed`, `approved`, `implementing`, `shipped`, `declined`,
`invalid`, `superseded` (the affected mechanism was replaced or removed). Never
store secrets or private target evidence here.
