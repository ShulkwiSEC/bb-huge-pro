# HackenProof — platform operational facts

Submission-target platform only (bb-huge does not wire HackenProof's MCP or
triage skills — see below). Report style reference:
`.opencode/references/report-style-hackenproof.md`.

## Submission mechanism
No REST API or MCP tool for submitting a report. Web dashboard form only
(`Submit Report` button on the program page). Editable for **5 minutes** after
submission, then locked — track status/comments/severity on the report page
after that. Some programs gate submission behind a minimum reputation-points
threshold or a paid per-report fee (refunded in full if marked Duplicate or
Valid) — an account/program-level constraint, not something bb-huge controls.

## Form field order
1. Target (exact in-scope asset)
2. Vulnerability category
3. Severity — preset tier or the built-in CVSS calculator (no Informational tier)
4. Title (cites CVE/CWE when available)
5. Vulnerability details
6. Validation steps (exact URL/IP/port + step-by-step reproduction)
7. File upload (optional field; max 5 files, 50MB each; extensions
   `bmp, gif, jpeg, png, pdf, mpeg, mp4, mov, csv, txt, zip, sol, rs, md, ts`
   — note `.sol`/`.rs`, this platform is Web3/smart-contract-heavy)

## Editor
Real Markdown: bold, italics, headers, blockquotes, numbered/bulleted lists,
fenced code blocks, a link button, a preview toggle, a markdown-guide button.
Images paste directly into the body from clipboard/file manager (no separate
upload step) — belongs in the markdown-image-capable platform group alongside
HackerOne/Bugcrowd/Intigriti/YesWeHack per `.opencode/rules/report-images.md`;
default to a `postimages_upload` link there anyway for a durable hosted copy.

## Severity taxonomy (web/mobile — own scale, not pure CVSS)
- Critical: payments manipulation, SQLi, RCE, command injection, business-logic
  flaws causing loss of user funds/assets.
- High: subdomain takeover on wallet/sensitive-asset domains, stored XSS, SSRF,
  sensitive-info leakage affecting >15% of users, file inclusion, auth bypass
  (full/partial), IDOR, medium-high privilege escalation.
- Medium: reflected XSS, subdomain takeover on non-wallet domains, 2FA bypass,
  sensitive-info leakage affecting 3-15% of users, CSRF, misconfigured exported
  Android components (unvalidated deeplinks/WebViews leaking session tokens).
- Low: HTML injection, subdomain takeover without business impact, no rate
  limiting on forms/public endpoints, content spoofing, broken link hijacking.
- No Informational tier exists.
- Separate smart-contract and blockchain-protocol severity tables exist but are
  out of scope for this pass (future web3 work).

## Tooling — deliberately NOT wired (operator decision, 2026-10-11)
Official MCP server (`https://mcp.hackenproof.com/mcp`, `X-Api-Key` auth from
`HACKENPROOF_API_KEY` in `.env`) and nine community skills already installed
at `.opencode/skills/hackenproof-*` are **triage/company-side tooling**
(`list_reports`, `get_report_details`, `change_state`, `change_severity`,
`add_comment`, bulk triage, duplicate detection, PoC grading, comment
templates, report handoff, quality scoring, fix verification, all-reports
export) — built for a program owner/triager reading reports already submitted
to them. Neither exposes a submission tool. bb-huge is a hunter tool, not a
triager, so the MCP stays unwired and the skills stay untouched for the
submission workflow. If HackenProof ever ships a submission API, revisit this.

Sources: docs.hackenproof.com (fetched 2026-10-11).
