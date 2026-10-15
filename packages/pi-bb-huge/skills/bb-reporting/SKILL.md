---
name: bb-reporting
description: Write an evidence-linked bug bounty report draft with clear preconditions, observed behavior, expected behavior, demonstrated impact, limitations and duplicate analysis. Use when a reviewed candidate needs a professional disclosure draft or final quality review.
---

# BB Reporting
Read the candidate, independent review and full supporting artifacts. Use `bb_findings(action="report")` to create the initial local draft, then fill its missing reproduction and impact sections from source evidence only. The exporter intentionally does not invent a proof of concept.

Write a concise title, affected asset, account ownership and preconditions, numbered reproducible observations, expected versus actual behavior, demonstrated security impact, reasonable remediation and evidence references. Distinguish demonstrated impact from a plausible escalation that has not been shown. Do not fabricate severity metrics or program policy language.

Keep credentials and unnecessary personal data out of the draft. Describe relevant response fragments instead of copying entire sensitive bodies. For a negative or insufficient finding, write a rejection/hold explanation instead of a confident vulnerability report.

Compare existing findings for the same mechanism and security boundary and record remaining duplicate uncertainty. Export a local Markdown draft, report its current candidate/review/attestation state and leave submission to the operator. Never claim acceptance, payment or publication without observable evidence.
