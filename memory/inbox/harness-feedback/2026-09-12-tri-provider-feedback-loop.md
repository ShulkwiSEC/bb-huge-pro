---
title: Tri-provider harness feedback loop
status: shipped
provider: all
reported: 2026-09-12
inbox_id: none (operator requested directly in this session)
---

# Tri-provider harness feedback loop

## Goal
Make every provider continuously preserve reproducible harness problems and
improvement features as one durable report/goal, update it through resolution,
and notify the operator when it is ready to ship.

## Impact
Harness failures and operator corrections currently remain in chat or isolated
agent memory, so later sessions repeat them and useful improvements are lost.

## Reproduction and evidence
1. Observe a provider workflow failure or propose a concrete harness feature.
2. Expected: one durable, deduplicated report/goal is updated and surfaced to the operator.
3. Actual: no mandatory cross-provider capture or ship-notification contract existed.

## Proposed change
Add a canonical harness-feedback rule, report template, bb-huge routing guidance,
workspace prompts, tri-provider synchronization, and parity tests.

## Acceptance checks
- [x] Claude, Codex, and OpenCode contain the feedback rule.
- [x] Rule requires durable deduplicated report/goal updates and operator notification.
- [x] Existing and future program workspaces reference the rule.
- [x] Harness parity and repository tests pass.

## Progress
- 2026-09-12: Report created; implementation in progress.
- 2026-09-12: Shipped. Both generated harness checks passed; full suite passed
  48 tests; existing program prompts regenerated.
