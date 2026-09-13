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

Full reference: `documentations/system/16-report-export.md`.

Related: [[report-export-typography]], [[operator-ui-preferences]], [[repo-architecture]], [[decisions]].
