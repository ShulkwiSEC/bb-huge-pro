# Intigriti — submission rule

Applies when the active program's platform is **Intigriti**. Load
`references/report-style-intigriti.md` (in your own harness) before writing, and
follow the platform-agnostic triage/verdict contract in `rules/reporting.md`.

Onboarding a new Intigriti program (not submitting)? Follow
`skills/bb-huge/references/intigriti-program-init.md` — the reusable init playbook.

## Intigriti tester account email

Intigriti programs provide a **Bug Bounty Tester Account Mail** address in the
form `<intigriti_username>@intigriti.me`. Use that address as the target-account
login identifier for Intigriti programs instead of inventing a disposable
address. For this operator, the address is `shulkwisec@intigriti.me`.

Record it with `bb_add_identity` using `email_provider="manual"` and a label such
as `intigriti-tester`; the address alone does not grant mailbox or account
access, so obtain/store any required password, OTP, or session separately. Keep
the normal self-registration gate and program policy checks for any additional
accounts.

## Sign your work with YOUR OWN provider name (load-bearing)

You run under exactly one provider harness — the one your system prompt pins with
"use only the {harness_dir} harness namespace." Attribute and submit **only** under the provider
identity that matches it, and **never** under another provider's name:

| Provider running this harness | Identity to use |
|---|---|
| opencode    | `opencode`   |
| opencode     | `opencode`    |
| OpenCode  | `opencode` |

Concretely: set `agent="<your identity>"` on `bb_create_finding`, `bb_log_observation`,
`bb_log_hypothesis`, `bb_create_draft`, and `bb_ask_operator`, and use it as the researcher
attribution in any Intigriti submission draft. If you are the opencode harness you are `opencode` — do
not sign as `opencode` or `opencode`; if you are OpenCode you are `opencode`, not `opencode`/`opencode`;
if you are opencode you are `opencode`, not `opencode`/`opencode`. One provider, one name, always your own.

## Before you write
- Read the program scope, exclusions, and bounty tiers; respect program rules (no automated
  scanners as evidence, no DoS, no social engineering).
- The vulnerability must be reproduced on an **in-scope** asset with the smallest safe request.
- One root-cause vulnerability per report. PoC / exploit steps are mandatory. Never paste raw
  scanner output as the report body.

## Intigriti submission fields (map the report to the form)
- **Title:** specific enough to identify the weakness, affected component, and demonstrated impact;
  choose the wording that best fits the finding.
- **Asset:** pick the exact in-scope asset (e.g. `developer.sbb.ch` under `*.sbb.ch`). If it isn't
  in the program's asset list, re-check scope — you may not submit it.
- **Endpoint / component:** the exact URL or path where it manifests.
- **Type:** closest match from Intigriti's dropdown.
- **Severity:** justify with CVSS 3.1 (vector + score) and the concrete impact tier; do not inflate.
- **Description:** include Feature Context (what the feature does, who uses it, what data it handles)
  wherever it makes the security boundary easiest to understand.
- **PoC / Impact / Remediation:** clear reproduction from a clean state, the exact
  request/response evidence (credentials + unrelated PII redacted), the real impact on the in-scope
  asset, and a concrete fix.

## The operator gate (never bypass)
bb-huge prepares submission-ready reports; it does **not** submit externally on its own. Snapshot a
draft (`bb_create_draft`), rewrite the finding to Intigriti's format, and set `status=confirmed`.
**External submission and follow-up always require operator approval** — permission to hunt is never
permission to submit. Route the ask through `bb_ask_operator` under `rules/operator-questions.md`.
