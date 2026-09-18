# HackerOne — Report Style (Markdown IS supported)

Markdown renders on HackerOne — use it. This is the opposite of Bugbounty.sa.

## Title format
`[Vuln class] in [feature/endpoint] leading to [impact]`
Concrete, no fluff. e.g. `IDOR in /api/invoice/{id} leaking other tenants' invoices`

## Structure (use these H2/H3 headers)
```
## Summary
One-paragraph feature context + what + impact. Open with what the feature DOES,
not what the bug is. E.g. "The Order History feature at /api/v2/orders/{id}
lets authenticated customers retrieve past purchases, including billing address
and partial payment info. An IDOR vulnerability in this endpoint allows any
authenticated user to access any other user's order records by manipulating the
{id} parameter."

## Affected Asset
`https://target/...`

## Severity
High — CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N (7.5)

## Steps to Reproduce
1. ...
2. ...

## Proof of Concept
Request/response in fenced code blocks. Payload in a code block.

## Impact
Attacker capability + business consequence.

## Remediation
Specific fix.
```

## HackerOne specifics
- Use fenced code blocks (```) for requests, responses, payloads.
- Inline `code` for parameter/endpoint names.
- Attach screenshots/video via the attachment button (embed with the picker).
- CWE + CVSS: fill the structured fields, not just prose.
- One weakness per report; chain related steps but keep the root cause single.
- Load `.opencode/skills/bb-huge/references/hackerone-report-writing.md` for the full
  platform checklist before submitting.

## Submission form — required vs optional (official order)
Asset/scope (required) → report template (required, program-defined, pre-fills the
description) → **Weakness/CWE (required)** → Severity/CVSS (optional, via the built-in
calculator — program picks CVSS 3.0-custom / 3.1 / 4.0) → PoC/description (required) →
attachments (optional). Map your content into these; the asset must match an in-scope
program asset and the weakness is a CWE dropdown.

## HackerOne-flavored markdown extras
- Fenced code blocks take a language for highlighting (```http, ```python).
- Tables need a **blank line before** the table; pipe-delimited with a `---` header row.
- Also: `~~strike~~`, `==highlight==`, blockquotes, reference links.
- Attachments embed by ID: `{F:id}` inline, `F#id` as a reference — attach, don't link
  (HackerOne warns against external links pre-disclosure). Keep video PoCs < 2 min.
- CVE/CWE/CAPEC IDs and report IDs (`#12345`) auto-link; `@username` mentions work.
- HTML is sanitized (historic stored-XSS vector) — don't rely on raw HTML or `<details>`.

## Failure modes to design against
`N/A` (no real impact), `Informative` (real but no actionable impact / business
context), `Duplicate`, `Needs More Information`. Answer "what can the attacker do right
now?" in the impact section, and give a CVSS vector **with justification** — an
unjustified score gets downgraded.

## Tooling (read-only intel; never auto-submit)
- **Official API:** REST `https://api.hackerone.com/v1/` (HTTP Basic: token id + token
  value, from hackerone.com/settings/api_token/edit) and GraphQL `hackerone.com/graphql`.
- **HackerOne MCP:** `h1-brain` (Python, local SQLite + HackerOne API). It is wired
  for scopes, personal report history, and disclosed-report intelligence; it requires
  `H1_USERNAME` and `H1_API_TOKEN`.
- Community submit-capable MCPs exist (`alpernae/hackerone-mcp`, `Sicks3c/hackerone-mcp-server`)
  but any create/submit tool stays behind the operator gate — never auto-file.
