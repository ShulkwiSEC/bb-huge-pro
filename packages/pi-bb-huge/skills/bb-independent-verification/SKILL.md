---
name: bb-independent-verification
description: Challenge a candidate using a separate read-only review of supplied source evidence. Use for pre-report quality gates, false-positive checks, duplicate root causes and distinguishing researcher attestation from automatically inferred success.
---

# BB Independent Verification
Read the source artifacts independently of the original explanation. Use the `verifier` role with `bb_delegate` for a bounded local review. Provide relevant files and the claimed boundary; do not pass a desired conclusion.

Attempt to falsify the interpretation using benign alternative explanations, expected product behavior, account ownership, negative controls, duplicate root causes and incomplete evidence. State exactly what the supplied artifacts establish and what would still require an authorized live check. Do not claim to have reproduced anything by reading text.

Return one of supported-by-supplied-evidence, insufficient-evidence, or contradicted, with source identifiers and reasons. A role name or different reviewer string alone does not establish real independence; keep the worker run/artifact identity. The parent may record `bb_findings(action="review")` as reviewed or rejected, but never verified.

Leave final attestation to the operator using the CLI after their own verification. No model shell invocation may be used to simulate the operator. A verified database state is an attestation record, not cryptographic proof of exploitability or a guaranteed bounty.
