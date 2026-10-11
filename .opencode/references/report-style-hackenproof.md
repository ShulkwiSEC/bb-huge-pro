# HackenProof — Report Style (Markdown IS supported)

Markdown renders on HackenProof's own editor — bold, italics, headers,
blockquotes, numbered/bulleted lists, fenced ``` code blocks, a link button
(`[label](url)`), a preview toggle, and a markdown-guide reference button.
Images paste directly into the body from the clipboard/file manager — there is
no separate upload step in the editor itself. Treat this platform the same as
HackerOne/Bugcrowd/Intigriti/YesWeHack for the markdown-image rules in
`.opencode/rules/report-images.md` (default to a `postimages_upload` link for a
durable, hosted artifact; the editor's native paste is a platform-native
alternative, not the default path).

## Title format
`[Vuln class] in [feature/endpoint] leading to [impact]`, citing a CVE/CWE ID
when one applies. Concrete, no fluff — matches the HackerOne convention.

## Submission form — field order (official)
No REST API or MCP tool exists for submitting a report (see Tooling below) —
this is the web dashboard's `Submit Report` form, filled in this order:

1. **Target** — the exact in-scope asset from the program's own list. Double-check;
   the wrong asset delays triage.
2. **Vulnerability category** — the general class, used for triage routing.
3. **Severity** — either a preset (Low/Medium/High/Critical — **no Informational
   tier** on this platform) or HackenProof's built-in CVSS calculator. See the
   taxonomy below; justify the pick, don't just click a button.
4. **Title** — short, concrete, cites CVE/CWE IDs when available.
5. **Vulnerability details** — what the issue is, where it occurs, how it
   manifests, impact/risk, relevant context. Summarize (don't just link) any
   cited external article.
6. **Validation steps** — exact URL/IP/port plus step-by-step reproduction:
   requests, inputs, payloads, parameters, headers, and the exact behavior that
   confirms the bug.
7. **File upload** (optional field, but always use it — see Attachments below).

Map the prepared report into these fields in this order; do not improvise a
different structure.

## Body template (map into field 5 + 6 above)
```
## Summary
Feature context (what/who/data/auth-state) + the vulnerability + impact, same
opening paragraph as every other platform per `.opencode/rules/reporting.md`.

## Affected Asset
`https://target/...` (must match the Target field picked above)

## Severity
High — CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N (7.5)
(or: HackenProof taxonomy tier + the one-line reason from the table below)

## Steps to Reproduce
1. ...
2. ...

## Proof of Concept
Request/response in fenced code blocks. Screenshots/recording pasted inline
or linked per the image rule above.

## Impact
Attacker capability + business consequence.

## Remediation
Specific fix.
```

## Severity taxonomy (web/mobile — own scale, not pure CVSS)
HackenProof lets you pick a preset tier instead of a bare CVSS score. Justify
whichever tier you pick with the concrete evidence, same as a CVSS vector:

- Critical — payments manipulation, SQL injection, RCE, command
  injection, business-logic flaws causing loss of user funds/assets.
- High — subdomain takeover on domains linked to wallets/sensitive assets,
  stored XSS, SSRF, sensitive user-info leakage affecting >15% of users, file
  inclusion, auth bypass (full or partial), IDOR, medium-high privilege
  escalation (e.g. user reaching admin-only functions).
- Medium — reflected XSS, subdomain takeover on non-wallet domains, 2FA
  bypass, sensitive-info leakage affecting 3-15% of users, CSRF, misconfigured
  exported Android components (unvalidated deeplinks/WebViews loading
  attacker-controlled URLs that leak session tokens).
- Low — HTML injection, subdomain takeover without business impact, no
  rate limiting on forms/public endpoints, content spoofing, broken link
  hijacking.
- No Informational tier exists. A finding that doesn't clear Low isn't
  submission-ready here -- treat it as an observation instead.

Separate severity tables exist for smart-contract and blockchain-protocol
findings (this platform is Web3-heavy -- note the `.sol`/`.rs` attachment
extensions below). Out of scope for this pass; build those out when a web3
program on HackenProof actually needs them.

## Attachments
Max 5 files, 50MB each. Allowed extensions: `bmp, gif, jpeg, png, pdf,
mpeg, mp4, mov, csv, txt, zip, sol, rs, md, ts`. Always attach at least one
screenshot/recording as proof even though the field is optional -- see
`.opencode/rules/report-images.md` rule 3 (no report ships without images).

## Editing window and tracking
The report is editable for 5 minutes after submission, then locked. Track
status, severity changes, and triager comments on the report's own page after
that -- there is no further edit/withdraw.

## Program-level gates (account constraint, not a bb-huge control)
Some programs gate submission behind a minimum reputation-points threshold or
a paid per-report fee (refunded in full if the report is marked Duplicate or
Valid). bb-huge cannot do anything about this -- it's an account/program-level
constraint on the operator's HackenProof account. Note it in the handoff so a
blocked submission isn't a surprise, don't try to work around it.

## Failure modes to design against
Same discipline as every other platform: answer "what can the attacker do
right now?" before severity, don't inflate a tier past the evidence, and don't
assume Duplicate/Invalid status without checking existing public reports first.

## Tooling (no submission path exists -- web dashboard only)
HackenProof has an official remote MCP server
(`https://mcp.hackenproof.com/mcp`, auth via `X-Api-Key` from
`HACKENPROOF_API_KEY` in `.env`) and nine community Claude Code skills already
installed at `.opencode/skills/hackenproof-*`. Both are triage/company-side
tooling -- `list_reports`, `get_report_details`, `change_state`,
`change_severity`, `add_comment`, bulk triage, duplicate detection, etc. --
built for a program owner/triager reading reports submitted to them. Neither
exposes a submission tool; there is no REST API, CLI, or MCP call that creates
a HackenProof report. bb-huge is a hunter tool, not a triager, so this MCP
server stays unwired and those skills stay untouched for this platform's
submission workflow.

Submission is web-dashboard-only: prepare the Markdown body per the
template above, then the operator pastes it into the live form field-by-field
through the "Submit Report" button on the program page. External submission
and follow-up always require explicit operator approval, same as every other
platform (`.opencode/rules/reporting.md`).

Use the quality bar in `.opencode/references/report-example-bugbountysa.md`
(structure, not its fake values) for the finished body regardless of the
platform-specific field mapping above.
