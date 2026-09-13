---
name: project-finding-html-export
description: "Finding \"Export HTML\" dossier feature (started 2026-09-13) — ported oh-my-ctf writeup renderer, nh3-sanitized, server-rendered Writeup tab for parity"
metadata: 
  node_type: memory
  type: project
  originSessionId: 99028aa7-3612-49ac-abb2-4b7e1c80565e
  modified: 2026-09-13T17:13:02.107Z
---

Operator asked (2026-09-13) for a download-as-HTML report button on findings, modeled on
/data/Work/oh-my-ctf writeup export (src/oh_my_ctf/web/writeups.py + templates/writeup_download.html
+ _writeup_enhancements.html). Markdown features copied verbatim; visual design is bb-huge's own
(dark violet-grid cover, severity-colored glow orb echoing the logo, light body, bb gradient rules).

Decisions: download only (no reader page); Writeup tab switched to the same server renderer so
portal == export. Raw HTML in findings (XSS PoCs) is sanitized with nh3 — oh-my-ctf's renderer
passes raw HTML through, unsafe for reports sent to triagers. Operator prefers mixed typography
(several fonts/sizes/colors on one page): export uses Fraunces + Space Grotesk + Inter + JetBrains Mono.

Built 2026-09-13: app/reports.py (`report_md` filter), GET /findings/<id>/report.html,
templates/findings/report/, static/brand/bb-huge-mark.webp, tests/test_report_export.py (5 pass).

**Why:** agent Markdown rendered by client `marked` (breaks:true) differs from Python-Markdown.
**How to apply:** new PNGs in app/static go to Git LFS (`*.png` rule) and existing ones are unpulled
pointers; the real logo lives embedded in favicon.svg — use non-PNG brand assets. Related: [[reference-oh-my-ctf-prior-art]].
