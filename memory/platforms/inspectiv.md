# Inspectiv — platform operational facts

Portal `app.inspectiv.com`; API `https://api.bounty.inspectiv.com/api` (auth
`Authorization: Token <INSPECTIV_API_TOKEN>`). Report style reference:
`.opencode/references/report-style-inspectiv.md`. MCP server: `inspectiv` (in-repo,
`mcp_servers/inspectiv-mcp/`).

## Triage model
Two tiers: **Tier 1** validation by Inspectiv's own analysts, **Tier 2** by the
customer's internal security team. Inspectiv acceptance does NOT guarantee the customer
rewards. Severity is assigned by triage from demonstrated impact — there is no severity
field in the submission.

## Testing conduct (affects bounty eligibility)
- **`X-Inspectiv-Tester: shulkwisec` header on every testing request** — missing it can
  make a valid report ineligible for a bounty. `shulkwisec` is this operator's Inspectiv
  tester username (see "Operator tester identity" below).
- Rate limit ≤ 10 req/s, no bursts > 10s, no high-volume traffic. (The portal sync paces
  at 0.12s/req for this reason.)
- No create/delete/mass-modify of records; sandbox org when available; never touch data
  that isn't yours — if a bug exposes another user's data, stop and report immediately.
- One active researcher account only (multiple → ban). Low-quality/AI-generated spam →
  program or platform ban. KYC via PayPal or Payoneer before any payout; OFAC/restricted-
  party lists blocked.

## Report requirements
- PoC mandatory and demonstrated: video + screenshots + exploit code. No PoC → rejected.
- Markdown supported in `details`. One root cause per report.
- Duplicates matched by same endpoint OR same root cause.
- Out of scope / never reward: DoS, social engineering, functional UI/UX bugs,
  unvalidated scanner output. Confidentiality: no disclosure outside the platform.
- Respond promptly in report comments or risk Invalid / Informational downgrade.

## Submission fields (POST /api/submissions/new/)
`title` (required) + `program_uuid` (required); `description`, `details`,
`steps_to_reproduce`, `remediation`, `references`, `vulnerable_location`, `domain`,
`vulnerability_types` (free-form list). See `get_submission_template` for a program's own
template.

## Legal
Researcher Agreement: researcher keeps report ownership but grants Inspectiv a broad
perpetual license; findings are confidential. Each program can add its own requirements
(background check, NDA) that override platform defaults on conflict.

Sources: inspectiv.com/researcheragreement.html; inspectiv.com researcher start-up guide;
inspectiv.com "step-by-step guide to maximize payouts" (fetched 2026-10-09).

## Program initialization (onboarding a program into the portal)
Full reusable playbook: `.opencode/skills/bb-huge/references/inspectiv-program-init.md`
(linked from `core/init.md`). Durable platform facts that bite during init:

- **API blocks default User-Agents (403).** Use `requests` with
  `User-Agent: Mozilla/5.0` + `Authorization: Token <INSPECTIV_API_TOKEN>`; python
  `urllib` default UA is rejected. Server-side `app/inspectiv.py` already uses `requests`.
- **`GET /api/programs/{uuid}/` → `details` (markdown) is the real scope.** The
  `domains[]` field is only registrable domains, not the asset list / tiers / RoE.
  Always parse `details` (Scope asset table, RoE, Out-of-Scope, Key Notes).
- **Program name = `title` minus the trailing `(Updated M.DD)`.** `company_name` is
  the parent org (Backlight→ftrack; Razer has 7 listings). Match this + `platform=Inspectiv`
  and the sync `notes` shape so the Programs-page "Sync Inspectiv" upserts, not duplicates.
- **Logo `image` is a signed S3 URL that expires (~30 min) and 403s once stripped.**
  Download bytes now → self-host `app/static/logos/<slug>.png`; never store the URL.
- **Behaviour varies per program — never assume.** `X-Inspectiv-Tester` header is
  always required, but VPN (BigCommerce requires a US VPN + fixed source IP; ftrack
  none), self-signup (usually none → creds via programs@inspectiv.com, subject
  "<Program> Credentials Request"), and even which vuln classes are in scope differ.
  Some programs INVERT the general exclusion list (ftrack brings pre-auth ATO, login
  brute-force, session fixation, subdomain takeover, username enum INTO scope).
- **`bb-init-workspace.py` writes an unusable `scope.yaml`** for Inspectiv (dumps the
  `scope_in` markdown table verbatim, `out_of_scope: ["*"]`). Overwrite it by hand with
  clean host entries after running the script.
- **Existing-report check:** `GET /api/submissions/list/?program=<uuid>` → `count`.
  `published-findings/all/` 400s "access denied" for a normal token.
- **Dev-server logo quirk:** Werkzeug dev server 404s `/static/logos/*` for ALL
  programs (committed logos too); serves fine under waitress/prod. Not a per-program bug.

Reference programs initialized this way: `programs/bigcommerce/` (id 33, VPN+signup,
broad scope) and `programs/ftrack/` (id 34, no VPN, authenticated-only, two tenants).

## Operator tester identity (this machine)
The `X-Inspectiv-Tester` username for this operator/machine is **`shulkwisec`**.
Send `X-Inspectiv-Tester: shulkwisec` on every testing request to any Inspectiv
program (missing it voids bounty eligibility). This is a username, not a secret —
it does not grant access by itself; account credentials are still per-program
(request via programs@inspectiv.com). When initializing a new Inspectiv program,
fill the header with `shulkwisec` rather than leaving the `{researcher-username}`
placeholder.
