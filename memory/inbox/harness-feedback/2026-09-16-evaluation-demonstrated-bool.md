---
title: Validate impact.demonstrated type before evaluation
status: shipped
provider: codex
reported: 2026-09-16
inbox_id: 9df5739c76214077b0232d5f15fc31a6
---

# Validate impact.demonstrated type before evaluation

## Goal

Make `bb_run_evaluation` reject malformed `impact.demonstrated` values with a
structured `INVALID_EVALUATION` response instead of raising an unhandled
server exception.

## Impact

An evaluation request with the accepted-looking JSON shape
`impact.demonstrated: true` crashes the portal evaluator with
`TypeError: 'bool' object is not iterable`. This prevents validation of a real
finding, loses the normal evidence decision, and exposes the harness's Flask
debugger response to the caller.

## Reproduction and evidence

1. Call `bb_run_evaluation` with a valid hypothesis subject and
   `facts.impact.demonstrated` set to the boolean `true`.
2. Expected: a structured validation error identifying that the field must be
   a list of concrete consequences, or normalization to a one-item list.
3. Actual: HTTP 500-style Werkzeug debugger response with
   `TypeError: 'bool' object is not iterable` at `app/evaluation.py:441`.
4. Workaround: send `impact.demonstrated` as a list of strings.

## Proposed change

Validate or normalize the field at the API/evaluator boundary before the list
comprehension in `app/evaluation.py`; keep the canonical contract as a list of
consequence strings and return the existing structured `INVALID_EVALUATION`
error for booleans and other non-iterables. Add a regression case in
`tests/test_evaluations.py`.

## Acceptance checks

- [x] Boolean `impact.demonstrated` returns structured `INVALID_EVALUATION`
      without a traceback.
- [x] A list of consequence strings continues through evaluation unchanged.
- [x] Non-string iterable values are rejected or normalized deterministically.
- [x] API and local evaluator tests pass.
- [x] Claude, Codex, and OpenCode parity verified when applicable (shared portal
      code path; no provider-generated copy involved).

## Progress

- 2026-09-16: Report created after reproducing the crash while validating
  hypothesis 39. Workaround applied in the pending retry; next: operator
  review and root-cause fix.
- 2026-09-16: Operator answered the linked Inbox review with “Review later”,
  so the proposed fix remains unshipped. A temporary boundary check and API
  regression test passed under `.venv`, then were reverted pending explicit
  ship authorization.
- 2026-09-16: Operator explicitly requested commit. Added the evaluator
  boundary check and API regression coverage; targeted tests passed. Status:
  shipped.
