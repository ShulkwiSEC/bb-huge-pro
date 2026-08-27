# HackerOne — Report Style (Markdown IS supported)

Markdown renders on HackerOne — use it. This is the opposite of Bugbounty.sa.

## Title format
`[Vuln class] in [feature/endpoint] leading to [impact]`
Concrete, no fluff. e.g. `IDOR in /api/invoice/{id} leaking other tenants' invoices`

## Structure (use these H2/H3 headers)
```
## Summary
One-paragraph what + impact.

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
- Load `.claude/skills/bb-huge/references/hackerone-report-writing.md` for the full
  platform checklist before submitting.
