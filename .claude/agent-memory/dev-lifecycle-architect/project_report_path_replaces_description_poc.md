---
name: project_report_path_replaces_description_poc
description: Finding/Hypothesis.report_path (workspace .md file) replaced description/poc as the report SSOT; bb_promote_hypothesis is gone
metadata:
  type: project
---

`Finding.report_path`/`Hypothesis.report_path` (added 2026-10-11, migration
`20261011_report_path` in `app/migrations.py`) point at a workspace
`findings/<slug>.md` file that is now the single source of truth for report
content — `POST/PATCH /findings` and `POST /hypotheses/<id>/promote` no longer
accept `description`/`poc` in the body (silently ignored, not errored). The
legacy `description`/`poc` columns stay on `Finding` only as a read fallback
for pre-migration rows (never written to by new code).

**Why:** the old design let an agent write a thin DB copy of the report while
`.claude/rules/reporting.md`'s "Filesystem mirror" rule separately demanded a
full hand-authored workspace file — two independent copies that drifted. Now
there is one file; the DB only stores its path.

**Resolution helper:** `app/workspaces.py::resolve_report_path(program, path)`
is the validation boundary (rejects absolute/`..`/wrong-extension/missing/
<200-byte/symlink-escape paths) — used both to validate writes in
`app/routes/api.py` and to read content back in `Finding.to_dict()` /
`Hypothesis.to_dict()` / `canonical_report_sections()` / `finding_markdown()`
via the paired `read_report_content(program, path) -> (content, error)`
(never raises).

**report_path is only required when a program can be resolved** (via
`hypothesis_id` or an explicit `program_id`) — a judgment call, not literally
spec'd, made because several tests/flows create a programless orphan-import
`Finding` with nowhere to put a workspace file.

**MCP surface:** `bb_create_finding`/`bb_update_finding` were renamed to
`bb_create_finding_path`/`bb_update_finding_path`; `bb_promote_hypothesis` was
deleted entirely — promotion is now just
`bb_create_finding_path(hypothesis_id=...)` with no `report_path` (it inherits
the hypothesis's, set earlier via `bb_update_hypothesis(report_path=...)`).
See [[reference_harness_integrity]] for the sync step this required
(`scripts/sync_harness.py`).
