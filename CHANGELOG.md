# Changelog

## 2026-09-18

- Added the shared `vuln-eval-2` autonomous vulnerability evaluation core.
- Added protected DRAFT→review→triage→remediation→retest lifecycle transitions,
  immutable TestRuns/events/drafts, field-aware profiles, typed scope precedence,
  evidence-backed severity, duplicate/root-cause checks, bounded adversarial review,
  remediation/retest records, and executive program aggregation.
- Added matching REST and thin MCP surfaces and synchronized Claude, Codex, and
  OpenCode behavioral contracts from the canonical `.claude` source.
- Added native `vulnerability-evaluator` agents/skills for all three providers,
  drift/parity fixtures, lifecycle activity UI, and separate platform/bounty outcome records.
