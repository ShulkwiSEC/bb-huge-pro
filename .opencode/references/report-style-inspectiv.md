# Inspectiv — Report Style (Markdown IS supported)

Inspectiv (`app.inspectiv.com`, API `api.bounty.inspectiv.com`) renders Markdown in the
report fields — use it. Severity is **not** submitted: a two-tier triage assigns it from
the demonstrated impact (Tier 1 = Inspectiv's own analysts, Tier 2 = the customer's
internal team). Inspectiv accepting a report does **not** guarantee the customer pays —
write for a professional external triager who must replicate the bug and a customer who
decides the bounty.

## Title format
`[Vuln class] in [feature/endpoint] leading to [impact]`
Concrete, no fluff. e.g. `IDOR in /api/invoice/{id} exposing other tenants' invoices`.

## Submission form — field map (POST /api/submissions/new/)
Map the finding into these exact fields (`title` + `program_uuid` are the only required
API fields; fill the rest for a complete report):

| Inspectiv field | Put here |
|---|---|
| `title` | the title above (REQUIRED) |
| `description` | one-paragraph Feature Context + what + impact (the Summary) |
| `details` | full technical detail, Markdown — root cause and analysis |
| `steps_to_reproduce` | numbered, clean-state reproduction |
| `remediation` | concrete fix |
| `references` | CWE/CVE/OWASP links and prior art |
| `vulnerable_location` | exact URL/path/parameter where it manifests |
| `domain` | the in-scope domain affected (must be in program scope) |
| `vulnerability_types` | free-form type name(s), e.g. `IDOR`, `Stored XSS` — the platform triages severity, so this is a label, not a severity claim |

There is **no severity field** in the submission. State the evidence-backed CVSS vector
and your severity rationale inside `details` (triage uses it, but assigns its own).

## Body template (goes in `description` + `details`)
```
## Summary               → description
One-paragraph Feature Context (what the feature does, who uses it, what data it
handles, auth state) + the vulnerability + the concrete impact.

## Affected Asset        → vulnerable_location + domain
https://target/path?param=   (must match an in-scope program domain)

## Severity Rationale    → details
CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N (7.5) — justify the vector; triage assigns
the final rating from demonstrated impact, so demonstrate it, don't just assert it.

## Steps to Reproduce    → steps_to_reproduce
1. ...  (from a clean state, smallest safe request)

## Proof of Concept      → details
Request/response and payload in fenced code blocks. PoC is MANDATORY (below).

## Impact                → details
What the attacker can do RIGHT NOW + business consequence.

## Remediation           → remediation
Specific fix.
```

## Inspectiv specifics (load-bearing)
- **PoC is mandatory and must be demonstrated, not described.** Triage will not accept a
  report without a working PoC: include **video + screenshots + exploit code**. "It is
  theoretically possible" with no demonstration is rejected or rated Informational
  (no bounty).
- **Impact drives severity and payout.** A more severe *demonstrated* impact raises both.
  Chaining issues (e.g. IDOR + XSS) to show greater risk is encouraged and raises severity.
- **Scope is strict.** Read the full Program Description, Scope, and Out-of-Scope before
  testing and **re-check scope before submitting** — out-of-scope is the most common
  rejection, rated Informational or rejected.
- **Markdown** renders: fenced code blocks (```http / ```python) for requests, responses,
  payloads; inline `code` for params/endpoints; tables need a blank line before them.
- **One root-cause vulnerability per report.** Duplicates are matched by **same endpoint
  OR same root cause** — not just a similar title.
- **Respond promptly** in report comments; slow/no response downgrades to Informational
  or closes the report as Invalid.

## Out of scope / never-reward (platform-wide, program may add more)
Denial of Service, social engineering (phishing/vishing/etc.), functional UI/UX bugs,
and **unvalidated automated-scanner output**. Confidentiality: never publish or share a
finding outside the Inspectiv platform.

## Testing conduct (enforced — affects eligibility)
- **`X-Inspectiv-Tester: shulkwisec` header on EVERY testing request** (this operator's tester username is `shulkwisec`). Testing
  without it can make an otherwise valid report **ineligible for a bounty**.
- Rate limit ≤ **10 req/s**, no sustained bursts > 10s; no high-volume traffic.
- Do not create, delete, or mass-modify records; use a sandbox org when one exists; never
  touch production data that isn't yours. If a bug exposes another user's data, **stop and
  report immediately** — do not keep exploring.

## Failure modes to design against
`Informational` (no demonstrable impact / out of scope), `Duplicate` (same endpoint or
root cause), `Invalid` (unreproducible / no PoC / no response to triage). Answer
"what can the attacker do right now?" with a demonstrated action, and justify the CVSS
vector — an unjustified or inflated score gets downgraded.

## Tooling (read-only intel; never auto-submit)
- **API:** `https://api.bounty.inspectiv.com/api` — header auth `Authorization: Token <INSPECTIV_API_TOKEN>`.
  `GET /programs/short-list/` (catalog), `GET /programs/{uuid}/` (scope + `submission_template`),
  `POST /submissions/new/` (submit).
- **Token:** `INSPECTIV_API_TOKEN` in the repo `.env` (from app.inspectiv.com settings).
- **MCP:** `inspectiv` — in-repo server at `mcp_servers/inspectiv-mcp/server.py` (wired in
  all three harnesses). Read-only tools: `list_programs`, `get_program_details`,
  `get_program_scope`, `get_submission_template`, `export_scope`, `get_payout_summary`.
  `submit_report` is write-capable — **operator gate only**.
- **Portal:** finding detail → **Submit → Inspectiv** (dry-run preview first) and programs
  list → **↻ Sync Inspectiv**. Both are operator-initiated in the browser.

## The operator gate (never bypass)
bb-huge prepares submission-ready reports; it does not submit externally on its own.
Snapshot a draft (`bb_create_draft`), rewrite the finding to the field map above, set
`status=confirmed`. **External submission and follow-up always require operator approval**
(route via `bb_ask_operator`). Reuse the quality bar in
`.opencode/references/report-example-bugbountysa.md` (structure, not values).
