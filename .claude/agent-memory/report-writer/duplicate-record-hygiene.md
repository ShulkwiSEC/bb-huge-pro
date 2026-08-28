---
name: duplicate-record-hygiene
description: Kept (non-deleted) duplicate findings on NourNet must not read like active submission pitches — title and CVSS must stay consistent with the primary finding they duplicate
metadata:
  type: feedback
---

When a finding is kept as `status=duplicate` (not deleted) because it holds a
unique research trail, its title and CVSS/severity must not outpace what the
primary finding it duplicates actually claims.

**Why:** finding #2 (duplicate of #1, B2BKing CWE-306) was flagged by the
operator as "not ready to submit" even though it was never intended for
submission. Root cause: its title ended in "...WAF/sanitization are the only
barriers to a Critical chain" — pure submission-pitch framing — and its CVSS
(6.5) was higher than the primary finding #1's CVSS (5.3), despite #1 covering
the strictly larger merged evidence set and #2's own body explicitly
disclaiming the Critical chain as unconfirmed. A record kept for its research
trail still gets skimmed in the findings list, so overclaiming language there
is as misleading as overclaiming in a submitted report.

**How to apply:** when triaging a `duplicate` finding kept for its research
trail, check title + CVSS for internal consistency against the finding it
duplicates *before* leaving it. Prefix the title with something unambiguous
like `[DUPLICATE OF #N — RESEARCH TRAIL, NOT SUBMITTED]` and cap CVSS/severity
at or below the primary finding's score unless the duplicate genuinely proves
*more* impact (rare — if so, it likely shouldn't be marked duplicate at all).
Content/PoC/body do not need full platform Markdown reformatting for
non-submission records (only submission-bound findings get platform-formatted
per prior triage precedent) — but the title is user-facing in every findings
list view and must not misrepresent status.
