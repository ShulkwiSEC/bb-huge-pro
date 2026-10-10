---
title: Note API accepts a missing Finding; SQLite ID reuse leaks the orphan into an unrelated program
status: implemented-pending-cleanup
provider: all
reported: 2026-10-10
inbox_id: b79b4ca88a9f4b64ad5b43853944660f
---

# Note API accepts a missing Finding; SQLite ID reuse leaks the orphan into an unrelated program

## Goal
`POST /api/v1/findings/<id>/notes` must reject a missing `Finding` instead of
creating a detached `Note`. Finding deletion must continue to cascade-delete its
notes, and existing detached rows must be audited before cleanup.

## Impact
Cross-program data leakage. A `Note` written for a finding in one program can
resurface, verbatim, attached to an unrelated finding in a completely different
program once SQLite reuses the deleted finding's primary key. Concretely: a note
dated 2026-09-30 about an **ImmoScout24/FlowFact OAuth** test (program 24,
"Scout24") appeared in the `notes` array of a brand-new **BigCommerce** (program
33) finding the instant it was created with the reused id `27` — before any write
to that finding touched notes at all. A report-writer or operator reading that
finding's notes would see confidential detail from a different program's
engagement mixed into the current one.

## Reproduction and evidence
Observed live on the portal (`:5500`), not synthetic:

1. `bb_promote_hypothesis(67)` on program 33 (BigCommerce) created `Finding id=27`.
2. Its `notes` array was **not empty** on first read, despite the finding having
   just been created and no note ever added to it this session: it contained note
   `id=45`, `finding_id=27`, dated `2026-09-30T18:48:16`, about an unrelated
   ImmoScout24/FlowFact SSO flow — content belonging to program 24 ("Scout24"),
   not program 33.
3. Follow-up code and history review corrected the initial diagnosis:
   `Finding.notes` already has `cascade="all, delete-orphan"`; `git blame` dates
   it to commit `30392572` on 2026-05-22. A fresh SQLite application test confirms
   `db.session.delete(finding)` removes its note.
4. The actual write hole was `app/routes/api.py::add_note`: it constructed
   `Note(finding_id=fid, ...)` without loading the parent first. With SQLite
   `PRAGMA foreign_keys=0`, `POST /api/v1/findings/999/notes` returned 201 and
   persisted an orphan. The UI note route already used
   `Finding.query.get_or_404(fid)` and was not affected.
5. Deleting the reproduced BigCommerce finding 27 also removed leaked note 45,
   which is consistent with the existing ORM cascade and contradicts the original
   deletion-path theory.
6. A read-only audit of `instance/bb_huge.db` found 10 remaining orphan notes:
   note IDs `12, 13, 14, 46, 47, 48, 49, 50, 51, 52`, referencing missing
   finding IDs `51, 72, 112, 59, 373, 375`. `PRAGMA foreign_key_check` also found
   one unrelated orphan in `automation_runs`; it is outside this fix.

Expected: adding a note to a missing finding returns 404; deleting a finding
deletes all of its notes; a freshly-created finding never inherits detached notes.
Actual before the fix: the REST API accepted the missing parent and the detached
row could reappear on whichever future finding reused that ID.

## Proposed change
The API route now applies the same `Finding.query.get_or_404(fid)` parent check as
the existing UI route before constructing a note. No model, schema, migration, or
MCP change is needed. Existing orphan rows were audited read-only and deliberately
not deleted because they may contain recoverable research history; cleanup remains
an operator decision.

## Acceptance checks
- [x] `POST /findings/<missing-id>/notes` returns 404 and persists no Note.
- [x] `Finding.notes` backref already declares `cascade="all, delete-orphan"` in `app/models.py`.
- [x] `DELETE /findings/<id>` leaves zero `Note` rows with that `finding_id` (regression test).
- [x] A new finding that reuses a freed id has an empty `notes` array.
- [ ] One-time cleanup pass removes any pre-existing orphaned `Note` rows (audit query, not blind delete, since some may be legitimately recoverable research history — confirm with operator before deleting).
- [x] Claude, Codex, and OpenCode parity (server-side fix, provider-agnostic).

## Progress
- 2026-10-10: Report created by `claude` (report-writer) while promoting hypothesis
  67 on program 33 (BigCommerce). Worked around it in-session by deleting the
  affected finding 27 and re-promoting to a clean finding 28 (no stray notes).
  Did not attempt the model/migration fix myself (report-writer scope is the
  finding/report lifecycle, not portal core schema changes) — routed to the lead
  for operator review and dispatch to whichever agent owns `app/models.py`.
- 2026-10-10: Codex corrected the root cause, added the missing parent validation
  in `app/routes/api.py`, and added a regression covering missing-parent rejection,
  cascade deletion, SQLite ID reuse, and cross-program isolation. Targeted test
  and all 36 `tests/test_api.py` tests pass. The live database audit found the 10
  orphan notes listed above; no live rows were changed. Cleanup and portal restart
  remain pending operator/lead handling.
- 2026-10-10: Full validation compiled `app` and `mcp_server.py`, then ran 247
  tests. The note regression and all related API tests passed; the suite retained
  two unrelated failures in recon Graphify isolation and an existing direct
  Inspectiv status writer (`tests/test_recon_sync.py` and
  `tests/test_vuln_eval_parity.py`). `git diff --check` passed.
