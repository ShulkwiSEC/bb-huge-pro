---
name: canonical-report-sections-shared-by-3-surfaces
description: canonical_report_sections() backs the Writeup tab, the HTML export (download_report), and the Share-to-PrivateBin route — a fix to one ripples into all three, and tests encode the old behavior at all three call sites.
metadata:
  type: lesson
---

`app/services/vuln_eval.py::canonical_report_sections(finding)` is consumed by THREE
routes in `app/routes/findings.py`, not just the Writeup tab: `detail` (`/findings/<id>`),
`download_report` (`/findings/<id>/report.html`, the standalone HTML dossier), and
`share_finding` (`/findings/<id>/share`, POSTs to PrivateBin). `download_report_md`
is the one exception — it uses `app/reports.py::finding_markdown()` instead, which
was already correct (prefers `report_path` wholesale, no injected text).

**Bug fixed (2026-10-12):** the function used to inject a `**DRAFT — NOT VALIDATED**`
warning directly into the `description` string whenever there was no current TRIAGED
evaluation, and ignored `report_path` entirely when an evaluation DID exist (reconstructing
synthetic content from the evaluation draft body instead). Fix: `report_path` is now
unconditionally authoritative for `description`/`poc` when set; `canonical`/`draft_id`/
`missing_requirements` stay as separate structured fields for templates to render their
own status badge, never concatenated into the copyable content.

**Why this mattered beyond the Writeup tab:** removing the baked-in warning from
`description` also silently removed the ONLY place "DRAFT — NOT VALIDATED" text
appeared on the HTML export and the PrivateBin share paste — both are tested
(`tests/test_report_export.py`, `tests/test_vuln_eval_v2.py::test_new_draft_invalidates_report_readiness_on_all_surfaces`,
`tests/test_api.py` share test) to contain that exact string. Fixed by adding an
independent, surface-specific status notice at each of those two call sites instead
of relying on it being embedded in the shared content string:
- HTML export: a `.chip-draft` badge in `app/templates/findings/report/_cover.html`
  (styled in `report/_styles.html`, reusing the existing `.chip`/`.chip-sev` pattern).
- Share-to-PrivateBin: `app/routes/findings.py::share_finding` prepends the notice to
  `raw_content` itself (the PrivateBin paste is not a platform-submission copy buffer,
  so a status disclaimer there is correct, unlike in the Writeup tab's raw-copy-source).

**Lesson for next time:** before fixing a shared formatting function, grep every
caller AND every test asserting on its output — a test checking
`canonical_report_sections(...)["description"]` for specific text, or a page-level
`response.get_data()` substring check, can encode the bug as "expected behavior" at
more than one call site. `grep -rn "canonical_report_sections\|report_content"` across
`app/` and `tests/` surfaced all of them in one pass.

See [[project_report_path_web_ui]] for the earlier (form/promote) half of the
report_path web UI work this continues.
