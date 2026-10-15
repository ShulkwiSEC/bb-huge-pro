---
description: "BB 09-triage-gate: Apply the reporting gate"
---

Read the bb-workflow skill and current bb_status. Work on phase `09-triage-gate` only if preceding gates are closed.

Goal: Apply the reporting gate.
Required handoff: Reviewed candidate or explicit hold/reject; human attestation remains separate.

Use the source artifacts, bb_memory and bb_evidence tools. Delegate at most three bounded read-only local reviews where tasks are independent. Keep external browser/proxy actions operator-controlled and inside the approved program. Do not invent private mdpsec helper paths.

Write a short local handoff, capture it, and use its evidence digest to close this stage through bb_workflow. Do not claim that closing a stage proves a vulnerability.

Additional operator brief:
$ARGUMENTS
