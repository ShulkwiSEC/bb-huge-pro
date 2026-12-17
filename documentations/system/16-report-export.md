---
title: "16 — Finding HTML report export"
tags:
  - Reports
---

# 16 — Finding HTML report export

Every finding can be downloaded as one self-contained, bb-huge-branded HTML
dossier. The in-portal Writeup tab renders with the same function, so the
operator sees exactly what a triager will receive.

Report content is submission-ready only when the latest draft has the latest,
current `TRIAGED` evaluation from `vuln-eval-2` and the finding is still TRIAGED.
`report_readiness()` supplies the same check to export and submission preparation.
A replacement draft, stale evidence, or later rejection cannot reuse an older
approval. Unvalidated HTML, shared Markdown, and portal previews display
`DRAFT — NOT VALIDATED` with missing requirements; exporting does not validate
or submit a finding.

REST creation (`POST /api/v1/findings`) with `hypothesis_id` uses the same mandatory
current-APPROVE gate as hypothesis promotion, regardless of caller attribution or
legacy advisory settings. Attaching a hypothesis later uses this gate too.
Without a hypothesis, compatibility imports must provide a nonempty
`manual_import_reason`; it is saved in a provenance note under the caller's actual
agent name. Such imports remain unvalidated drafts. Declaring `manual` or `other`
alone is insufficient. Provenance is an audit trail, not proof or authorization
to mark a report ready. The session-authenticated manual UI remains available.

Prior art: `/data/Work/oh-my-ctf` challenge writeup export
(`src/oh_my_ctf/web/writeups.py`, `templates/writeup_download.html`,
`templates/_writeup_enhancements.html`, `tests/test_writeups.py`). The Markdown
feature set was copied verbatim; the visual design is bb-huge's own.

## Entry points

| Surface | Location |
|---|---|
| Button | **Export HTML** in `app/templates/findings/_detail_header.html` |
| Route | `GET /findings/<fid>/report.html` → `findings.download_report` (session auth, `login_required`) |
| Response | `text/html`, `Content-Disposition: attachment; filename="bb-huge-finding-<id>-<slug>.html"` |

The slug is `secure_filename(title.lower())[:60]`; non-ASCII titles fall back to
`report`. There is no REST/MCP endpoint yet — add one only when an agent needs it.

## Files

```
app/reports.py                                   render_report(): Markdown → sanitized HTML
app/routes/findings.py                           download_report + `report_md` Jinja filter
app/templates/findings/_writeup_enhancements.html KaTeX, Mermaid, extension CSS (portal + export)
app/templates/findings/_tab_writeup.html         Writeup tab, server-rendered via report_md
app/templates/findings/report/report.html        standalone shell (fonts, includes, chapters, footer)
app/templates/findings/report/_styles.html       all export CSS, inlined
app/templates/findings/report/_cover.html        dark cover: logo, chips, title, target, CVSS meter
app/templates/findings/report/_facts.html        program/platform/confidence/researcher/dates/tags
app/static/brand/bb-huge-mark.webp               logo, base64-embedded into every export
tests/test_report_export.py                      renderer, sanitizer, route, detail page, auth
```

## Content source: `report_path` (2026-10-11)

`Finding.report_path`/`Hypothesis.report_path` — a path to a hand-written
`findings/<slug>.md` file inside the program workspace, resolved by
`app/workspaces.py::resolve_report_path` (rejects absolute/`..`/non-`.md`/
missing/undersized/symlink-escaping paths) — is now the single source of
truth for report content. `POST`/`PATCH /api/v1/findings` and
`POST /hypotheses/<id>/promote` no longer accept `description`/`poc` in the
request body; those columns remain only as a read fallback for findings
created before this change. `canonical_report_sections()`
(`app/services/vuln_eval.py`) and `finding_markdown()` (this file) both prefer
the resolved file's content over the legacy columns when `report_path` is set.
`Finding.to_dict()`/`Hypothesis.to_dict()` expose the live file content as
`report_content` (plus `report_error` on a resolution failure) so the API/MCP
layer never needs a second round trip to read it. The MCP tools were renamed
`bb_create_finding_path`/`bb_update_finding_path`; `bb_promote_hypothesis` was
removed — promotion is `bb_create_finding_path(hypothesis_id=...)`, which
inherits the hypothesis's `report_path` when none is passed explicitly.

## Renderer contract (`app/reports.py`)

Python-Markdown + pymdown-extensions with oh-my-ctf's exact extension list and
config: tables, footnotes, attr_list, toc (heading ids), superfences with a
Mermaid fence, highlight (Pygments, inline line numbers, `hl_lines`),
inlinehilite, blocks admonition/details/tab/caption, tasklist, arithmatex.

Authoring syntax that works in the `report_path` file content (or, for legacy
rows, the `description`/`poc` columns):

````markdown
```python {linenums="1" hl_lines="2"}
code
```

/// danger | Root cause
text
///

/// details | Transcript
long output
///

/// tab | Response
...
///

- [x] reproduced

```mermaid
flowchart LR
  A --> B
```

$\varphi(n)$
````

For Bugbounty.sa findings, the Writeup tab renders the four submission fields
from the `## Summary`, `## Proof of Concept`, `## Impact`, and `## Remediation`
sections in the resolved report body (`report_path` content, or legacy
`description` for pre-migration rows). It does not render the separate `poc`
field again,
because that content belongs inside the platform's Proof of Concept section.
The preview keeps Quill's submission markup but uses the portal's dark surfaces,
typography, semantic colors, responsive spacing, and code treatment.

Python-Markdown differs from GitHub Markdown: a list needs a blank line before
it, and a single newline does not create a line break.

### Sanitization is mandatory

Findings contain live XSS payloads. oh-my-ctf passes raw HTML through; bb-huge
does not. `render_report` runs `nh3.clean` with an explicit tag/attribute
allowlist covering exactly the markup the extensions emit (`class`, `id`,
`data-linenos`, `data-tabs`, radio/checkbox `input`, `label[for]`, table
`text-align` style). Script/style content, event handlers, and `javascript:`
URLs are dropped; payloads inside code spans and fences stay as escaped text.
If a new extension's markup disappears, extend `_TAGS`/`_ATTRIBUTES` — never
remove the sanitizer.

## Design system

- **Cover:** `#07070d` night with the portal's 40px violet grid; a blurred orb in
  the severity colour (`--sev`) echoing the logo glow; severity/status/field/CWE
  chips; CVSS 3.1 meter with Low/Medium/High/Critical bands.
- **Body:** lavender paper `#fbfaff`; numbered chapters (Description, Proof of
  Concept) under a violet → blue → amber brand rule; empty sections are skipped.
- **Typography (operator preference — mixed faces, sizes, colours):** Fraunces
  for titles, chapter headings, quotes and footer; Space Grotesk for sub-heads,
  labels, table headers and fact values; Inter for body (larger lead
  paragraph); JetBrains Mono for code, chips and metadata. h3 violet, h4 amber
  small caps, blockquotes amber italic serif.
- **Severity colours:** critical `#ff4060`, high `#ff8c38`, medium `#ffc942`,
  low `#5ab4ff`, informational `#8a8aa8` (matches `base.html`).
- **Robustness:** titles, targets and fact values use `overflow-wrap:anywhere`;
  tables and code scroll; ≤640px stacks the CVSS block; A4 print keeps colours
  and avoids splitting code, tables, admonitions and quotes.

## Offline behaviour

The file is standalone except for Google Fonts, KaTeX and Mermaid CDNs. Offline,
fonts fall back to system faces and math/diagrams show their source text; all
content and the logo remain.

## Brand asset caveat

`.gitattributes` routes `*.png` to Git LFS and the existing PNGs in
`app/static/` are unpulled pointers. The only real logo is the image embedded in
`app/static/favicon.svg`; `bb-huge-mark.webp` was cropped from it with Pillow.
Keep brand assets in non-PNG formats.

## Validation

```bash
.venv/bin/python -m pytest tests/test_report_export.py -q
```

For a visual check, render a finding through the test client to a file and
screenshot it with headless Chromium (desktop, 390px mobile, and a
long-title/no-CVSS/no-content edge case). Restart the portal after changing the
route; install dependencies with
`uv pip install --python .venv/bin/python -r requirements.txt`.

## Extending

- New section (e.g. remediation field): add a `(title, source)` pair to
  `chapters` in `report.html`.
- New Markdown extension: add it to `_EXTENSIONS`, add CSS to
  `_writeup_enhancements.html`, widen the nh3 allowlist, extend the renderer test.
- Hypothesis/Notes tabs still render client-side with `marked` + DOMPurify;
  migrate them to `report_md` if parity is needed there.
