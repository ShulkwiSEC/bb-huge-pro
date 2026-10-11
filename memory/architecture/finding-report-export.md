---
type: architecture
tags: [portal, findings, reporting, export, markdown, ui]
status: active
---

# Finding HTML report export

Each finding downloads as a standalone branded HTML dossier from the **Export HTML** button
(`GET /findings/<id>/report.html`). The Writeup tab uses the same renderer, so portal and file
never diverge.

- Renderer: `app/reports.py` `render_report()` — oh-my-ctf's Python-Markdown + pymdown-extensions
  set (highlight with line numbers, admonitions, details, tabs, task lists, footnotes, KaTeX math,
  Mermaid), then `nh3` allowlist sanitization because findings carry live XSS payloads.
- Templates: `app/templates/findings/report/` (shell, styles, cover, facts) plus the shared
  `findings/_writeup_enhancements.html`.
- Logo: `app/static/brand/bb-huge-mark.webp`, base64-embedded. Static PNGs are Git LFS pointers.
- Prior art: `/data/Work/oh-my-ctf` writeup export; features copied, design is bb-huge's own.

**Content source (2026-10-11):** `Finding.report_path`/`Hypothesis.report_path` (a workspace
`findings/<slug>.md` path, resolved by `app/workspaces.py::resolve_report_path`) is now the single
source of truth for report content — `description`/`poc` columns are a read-only legacy fallback,
no longer written by the API. `canonical_report_sections()` (`app/services/vuln_eval.py`) and
`finding_markdown()` (`app/reports.py`) both prefer the resolved file content when `report_path` is
set. MCP: `bb_create_finding_path`/`bb_update_finding_path` (renamed from `bb_create_finding`/
`bb_update_finding`); `bb_promote_hypothesis` was removed — promotion is
`bb_create_finding_path(hypothesis_id=...)`, which inherits the hypothesis's `report_path`.

Full reference: `documentations/system/16-report-export.md`.

Related: [[report-export-typography]], [[operator-ui-preferences]], [[repo-architecture]], [[decisions]].
