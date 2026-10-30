---
title: vuln-eval-2 fails to resolve active program asset scope during finding triage
status: proposed
provider: opencode
reported: 2026-09-18
inbox_id: 55f7327569ae4154899d2c04400f568b
---

# vuln-eval-2 fails to resolve active program asset scope during finding triage

## Goal
Make vuln-eval-2 map canonical finding URLs to active program assets and saved scope clauses before applying the AMBIGUOUS_POLICY gate.

## Impact
Evidence-backed findings can be atomically moved to `NOT_APPLICABLE` with zero confidence and no severity simply because `matched_inclusion` is empty, forcing manual recovery and obscuring real triage results.

## Reproduction and evidence
1. Evaluate an in-scope finding for program 22 with canonical asset `https://admission.gov.sd/` or `https://mail.admission.gov.sd/`.
2. The program has active assets 93 and 96 and saved scope clauses for both hosts.
3. Expected: scope `IN_SCOPE` with the matching asset/clause.
4. Actual: evaluation 28–31 returned `NOT_APPLICABLE`, reason `AMBIGUOUS_POLICY`, and `matched_inclusion: []`.

## Proposed change
Normalize URL/host matching against active asset identifiers and program scope before treating policy as unresolved; preserve the finding evidence when the policy is already saved.

## Acceptance checks
- [ ] Apex and explicitly scoped subdomain URLs resolve to their active asset IDs.
- [ ] Wildcard subdomain URLs resolve to the wildcard clause without broadening out-of-scope hosts.
- [ ] An evidence-backed in-scope finding reaches technical triage instead of `AMBIGUOUS_POLICY`.

## Progress
- 2026-09-18: Report created. Next: operator review.
- 2026-09-18 (opencode): Shipped a related but narrower fix — the merged `AMBIGUOUS_POLICY`
  reason code (used for both scope-ambiguous and policy-ambiguous results) is now split
  into `AMBIGUOUS_SCOPE` and `AMBIGUOUS_POLICY`, and every `vuln-eval-2` decision now
  carries a `triage_decision.reason`/`.next_action`/`.severity_justification`/
  `.missing_breakdown` narrative (`app/vuln_eval.py`, rendered in
  `app/templates/findings/_tab_evaluation.html`). For this exact finding (program 22,
  `https://mail.admission.gov.sd/`), the UI now correctly reads "Ambiguous Scope" with a
  next action pointing at the program brief's scope section and `bb_add_asset` — instead
  of silently mislabeling a scope-mapping failure as a policy problem.
  **This does not fix the root cause this report describes.** `evaluate_scope()`
  (`app/vuln_eval.py:514`) still only resolves scope via `program.scope_in`/`scope_out`
  text rules plus a single `finding.asset_id` open-scope check gated behind a
  `policy.open_scope` flag — it never queries the program's active `Asset` table (assets
  93/96 for this program) or does canonical URL/host normalization against them. That's
  the actual gap named in "Proposed change" above and none of the acceptance checks are
  met yet. Status stays `proposed`.
