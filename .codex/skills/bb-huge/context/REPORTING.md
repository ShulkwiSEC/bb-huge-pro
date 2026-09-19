# Triage / reporting module
Load only after the candidate-finding gate in `CONTEXT.md` is satisfied.

## Triage first
Use the portal's vulnerability evaluator pipeline. Do not draft a full report while core exploitability/impact is still ambiguous.

A report candidate should have:
- affected in-scope asset and endpoint/workflow;
- concise violated security invariant;
- preconditions and attacker position;
- exact control and exploit/variant steps;
- reproducible evidence references;
- minimal safe PoC/exploit code when required;
- demonstrated impact, not only theoretical severity;
- known limitations;
- duplicate/expected-behavior check.

## Report format
Follow the current platform/program rules and the report reference named in `CONTEXT.md`; load the active provider's matching bb-huge/platform report reference only when needed. Use the program-required language. One vulnerability per report. Raw automated tool output is not a report body.

## Copy sync
The portal DB is source of truth. Use `bb_sync_workspace` as supported by the harness, reconcile `report_drift`, and never silently overwrite a submitted platform copy. When portal state differs from the submitted copy, prepare a fresh platform-format draft and flag the mismatch to the operator. External submission always requires operator approval.
