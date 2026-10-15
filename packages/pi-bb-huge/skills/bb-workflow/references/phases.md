# Phase map

This package adapts the public mdpsec ordering, not its private helper infrastructure. Phase gates record evidence handoffs; they do not schedule or execute attacks. The local IDs 07-validate, 08-verify, 08a-independent-review and 10-duplicate-check correspond to upstream 07-validate-escalate, 08-verify-escalate, 08a-independent-escalation and 10-self-duplicate-check.

## 00-recon
Map supplied observations and program boundaries. Close only after capturing: Asset inventory, provenance and unobserved surfaces.

## 01-access
Clarify permitted account roles and access. Close only after capturing: Owned-account role matrix; optional only when no authentication applies.

## 02-sweep
Compare covered surfaces in local evidence. Close only after capturing: Coverage matrix, distinct routes and information gaps.

## 03-closeout
Consolidate initial mapping. Close only after capturing: Deduplicated assets, route status and negative results.

## 04a-scope
Refresh program scope. Close only after capturing: Evidence-linked scope decision; explicitly optional.

## 04b-browser-walk
Inspect approved browser state. Close only after capturing: Correlated DOM/network notes, isolated account identities; optional.

## 05a-scope
Recheck candidate scope. Close only after capturing: Exact candidate asset and authorization reference.

## 05b-critical
Prioritize supported boundary hypotheses. Close only after capturing: Root-cause candidates and alternative explanations; no assumed severity.

## 06-triage
Reject weak interpretations. Close only after capturing: Candidate/hold/reject reasoning and duplicate signals.

## 07-validate
Review evidence sufficiency. Close only after capturing: Controls, preconditions and documented observed behavior.

## 08-verify
Independent verification planning/review. Close only after capturing: Source-supported conclusion and unresolved need for live confirmation.

## 08a-independent-review
Optional additional independent read-only pass. Close only after capturing: Separate reviewer identity, contradiction check and evidence references.

## 09-triage-gate
Apply the reporting gate. Close only after capturing: Reviewed candidate or explicit hold/reject; human attestation remains separate.

## 10-duplicate-check
Check root-cause duplicates. Close only after capturing: Duplicate decision and local report draft.
