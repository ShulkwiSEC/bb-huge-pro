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
- Fixed recon/hunter agents losing discovered attack surface between sessions: granted
  `recon-agent` the `bb_batch_add_assets`/`bb_batch_add_endpoints`/`bb_batch_add_recon` MCP
  tools and every hunter agent `bb_add_asset`/`bb_add_endpoint`/`bb_add_recon`, added
  matching persistence instructions to the agent bodies and to the portal-managed
  `CLAUDE.md` (`app/workspaces.py`) and `AGENTS.md` (`bb-init-workspace.py`) templates,
  synced `.codex`/`.opencode`, and regenerated all 21 existing program workspaces.
