# Bugbounty.sa — Rich Text Reports (NOT Markdown)

Correction to a long-standing assumption in this repo: **bugbounty.sa does not
render Markdown.** Report fields are edited in a Quill rich-text editor and
stored as HTML. Text pasted as Markdown shows up on the platform as literal
`**asterisks**`, `##` and backticks. This was confirmed by reverse-engineering
the live SPA bundle (see `documentations/bb-platfroms-docs/bugbounty-sa-api-doc.md`).

## Two ways a report gets its formatting right

1. **`bbsa` CLI (preferred, markdown-native).** The companion tool at
   `/data/Work/bbsa` converts Markdown to the exact HTML subset Quill stores, so
   a finding written in Markdown here submits correctly. It also validates
   locally before anything is sent. This is the clean bridge from bb-huge's
   Markdown findings to the platform's rich text.
2. **Web editor by hand.** If pasting into the Quill editor on the site, apply
   formatting with the toolbar buttons — do not paste Markdown syntax and expect
   it to render.

## What the editor actually supports (Quill toolbar)

- Headings: **h3 and h4 only.** There is no h1/h2; a `#` and `##` both collapse
  to the largest available heading. Do not rely on more than two heading levels.
- Emphasis: **bold**, underline, strikethrough. **No italic button** — prefer
  bold for emphasis.
- `code-block` and inline `code`.
- Ordered and bullet lists — **one level, no nesting.** Nested lists flatten.
- Blockquote, links, text color, text alignment.
- **No tables, no footnotes, no task lists, no embedded Markdown images.**
- Each body field caps at **5000 characters of stored HTML** (not visible text).

## Report structure (fixed fields, not free prose)

A report is not one Markdown blob. The platform splits it into metadata plus
four rich-text body sections:

- Metadata: `title`, `domain` (scheme+host, e.g. `https://x.com`, or a bare
  IPv4), `endpoint` (a path, e.g. `/api/v1/users`), `type` (an exact value from
  a fixed 228-entry vulnerability taxonomy — see `bbsa reports types`),
  `parameter` (`[A-Za-z0-9_-]` only).
- Body: `summary`, `poc`, `impact`, `remediation`.
- Three required legal agreement checkboxes.
- Attachments are PNG/JPEG/PDF ONLY, max 5 per report. The /uploads endpoint
  rejects any other type ("must be a file of type: image/jpeg,image/png,
  application/pdf") — a .py/.txt/.json attachment 422s the submit. So the PoC
  script and text/JSON evidence go INLINE in the report body as fenced code
  blocks; only screenshots (.png) or PDFs are attached. The bbsa draft records
  local files through repeatable `--attach` flags and now refuses a bad type at
  draft/push time; the operator-gated push uploads them via `POST /uploads` with
  `type=reports` — the bucket the SubmitReport dropzone uses — and sends the
  returned IDs in the report's `attachments` list. (`bug_reports` is a different
  upload bucket the report create flow rejects; using it 422s the submit — the
  earlier "d3 push errors" bug, fixed in bbsa.)

The submission API has no severity or CVSS field. Put the evidence-backed CVSS
vector and severity in Summary. The platform may display `Unspecified` until
its triage workflow assigns the badge.

## Submission is irreversible

A researcher **cannot edit, withdraw, or delete a report once submitted** — the
platform gates edit permission to admins and triagers only. There is no undo.
This is why submission always requires explicit operator approval and why every
report is reviewed as a draft first. Never file a test or placeholder report.

Full copy-paste template: `.opencode/references/report-style-bugbountysa.txt`.
Every report must also follow the active program's rules (PoC requirements,
one-vulnerability-per-report, scope, no scanner-output bodies).

See [[platforms]] and [[reporting]].
