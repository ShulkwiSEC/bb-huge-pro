---
name: report-path-web-ui
description: How the findings form and hypothesis tab were reworked around report_path (commit b7f419f) — the materialize-from-textarea pattern and its shared helper.
metadata:
  type: project
---

Backend migrated `Finding`/`Hypothesis` report content from DB `description`/`poc`
columns to `report_path` (a `.md` file in the program workspace, validated by
`app/workspaces.py::resolve_report_path`). The web dashboard (findings form,
hypotheses tab) was never updated to match — dispatched to me by the lead,
implemented in commit `b7f419f`.

**Decision:** rather than make a human pre-write a file on disk before the web
form would accept it (mirroring the agent contract literally), the server
*materializes* whatever the human types into a single Markdown textarea into
the real workspace file at save time (`app/workspaces.py::write_report_file`),
then runs it through `resolve_report_path` — the same boundary the API uses —
before setting `report_path`. So a web-typed report is byte-identical in
status to one an agent wrote directly; there is no separate DB-only text path
for program-linked records anymore.

**Why materialize instead of requiring a pre-existing path:** keeps the human
UX as simple as the old inline textarea while still guaranteeing the stored
column always has a real backing file — no divergent UI-only data path (see
`.claude/rules/operator-ui-preferences.md` / my own role brief's "never a
divergent UI-only data path" boundary).

**Path convention:** first save computes `findings/<id>-<slug>.md` for a
Finding (matches `rules/reporting.md`'s agent convention exactly) or
`findings/hyp-<id>-<slug>.md` for a Hypothesis (the `hyp-` prefix avoids ID
collisions with Finding IDs, since Hypothesis IDs are a separate sequence).
Every edit after that reuses the same `report_path` — filename never changes
even if the title does, intentionally, to avoid path-rename churn.

**Gates added to match the API exactly:**
- A program-linked Finding cannot be saved without report content (mirrors
  the API's `REPORT_PATH_REQUIRED`). Orphan findings (no `program_id` — 2
  legacy records with no workspace) keep the old free-text description/poc
  fields untouched; that branch is permanent, not a migration step.
- `Hypothesis` "Promote → Finding" is `disabled` (with a tooltip) until
  `report_path` is set, and promotion now sets `Finding.report_path =
  hypothesis.report_path` (inherited) instead of reading `description`/`poc`
  off the promote form — mirrors `bb_create_finding_path(hypothesis_id=...)`.

**Bug found and fixed as a side effect:** `findings.edit_finding()` was
unconditionally doing `finding.program_id = request.form.get("program_id",
type=int) or None` on every edit save — but the edit form never renders a
`program_id` input (only the *create* form does, and only when arriving via
`?program_id=`). This silently wiped every finding's program link on every
single edit, forever. Removed the line entirely; there's a separate
`findings.update_program` route for intentional relinking. Worth remembering
if an old finding is found with `program_id=None` that "shouldn't" be orphaned
— it may be a casualty of this pre-existing bug, now fixed.

**Verification approach:** did NOT touch the shared live `:5500` portal
process (other sessions may be using it, per [[feedback_concurrent_git_stash_reverts_edits]]-style
caution about concurrent agents). Instead wrote a throwaway smoke script using
the exact `tests/test_api.py` `TestConfig`/temp-dir pattern (temp SQLite DB +
temp `PROGRAMS_ROOT`) driven via Flask's test client, covering the full
create/edit/promote flow end to end. This is the right pattern for verifying
Flask UI/route changes here without needing a browser or disrupting shared
state — reach for it again before assuming a live-browser check is the only
option.
