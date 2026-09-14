---
title: update_finding silently orphans a finding when program_id is null
status: shipped
provider: all
reported: 2026-09-14
inbox_id: a679aa74fbe741ee9ce46ffda6deea90
---

# update_finding silently orphans a finding when program_id is null

## Goal
A finding cannot be silently detached from its program. `PATCH /findings/<id>`
must reject or ignore a `program_id` that is null/0/missing-program, so a
confirmed finding never disappears from its program brief.

## Impact
Two Zain.App (program 15) findings were observed orphaned (`program_id=null`):
finding 10 (report-writer restored it) and finding 11 — a **confirmed high** that
was invisible in `bb_get_program_brief(15)` (brief showed `by_status.confirmed: 0`
and finding 11 absent from `recent_findings`) until I re-attached it via REST PATCH.
An orphaned finding drops out of program stats, the brief, workspace sync
(`_refresh_program_workspace` only fires when `finding.program_id` is truthy), and
report queues — the lead can conclude a program has no confirmed findings when it
does. Lifecycle truth is corrupted silently, with no error.

## Reproduction and evidence
Ruled OUT the earlier diagnosis (report-writer's flag that "`bb_update_finding`
nulls program_id when the field isn't in the payload"). Reproduced live on the
portal (`:5500`), scratch finding created + deleted:

1. `POST /findings {title,target,program_id:15}` → `program_id=15`.
2. `PATCH /findings/<id> {status:"n/a"}` (no program_id) → `program_id=15`. **Preserved.**
   (`_apply_fields` at `app/routes/api.py:152` only setattrs a field `if field in data`.)
3. `PATCH /findings/<id> {program_id:null}` → `program_id=None`. **Orphaned, no error, no guard.**

Expected: step 3 either rejects (400) or is a no-op; a confirmed finding must not
be detachable to null. Actual: the finding is silently orphaned.

Note: the MCP `bb_update_finding` tool schema (`mcp_server.py:236`) exposes no
`program_id` param, so agents can neither intentionally reassign a finding nor
(via that tool) send the null — yet findings are still ending up orphaned,
implying an explicit-null PATCH somewhere in a prior session. The root-cause fix
is the server guard; a `program_id` param on the MCP tool for intentional
reassignment is a secondary nicety.

## Proposed change
`app/routes/api.py::update_finding` (~L551): drop `"program_id"` from the blanket
`_apply_fields` list and handle it explicitly — only reassign when the value is a
valid existing program id; treat null/0 as no-op (or 400). Smallest diff, one file.
Optionally add `program_id` to the `bb_update_finding` MCP schema for deliberate
moves once the server guards null.

## Acceptance checks
- [x] `PATCH /findings/<id> {program_id:null}` returns 400 and leaves `program_id` unchanged.
- [x] Zero and nonexistent program IDs are rejected without detaching the finding.
- [x] `PATCH /findings/<id> {program_id:<other valid id>}` reassigns and refreshes both workspaces.
- [x] `tests/test_api.py` covers omitted, invalid, and valid `program_id` updates.
- [x] Claude, Codex, and OpenCode parity (server-side fix, provider-agnostic).

## Progress
- 2026-09-14: Report created; superseded report-writer's misdiagnosis with a live
  repro. Two findings (10, 11) were already orphaned; finding 11 re-attached. Next:
  operator review → dispatch dev-lifecycle-architect for the server guard + test.
- 2026-09-14: Shipped the API guard in `app/routes/api.py`. Invalid program IDs
  return 400/404 without mutation; valid moves refresh the old and new workspace
  mirrors. Added the regression test and verified all 30 `tests/test_api.py` tests pass.
