---
title: Harness doctor reports stale capability health
status: proposed
provider: all
reported: 2026-09-16
inbox_id: none
---

# Harness doctor reports stale capability health

## Goal
Make `scripts/harness_doctor.py --json` accurately validate the generated skill graph and the effective project-scoped opencode MCP configuration.

## Impact
Self-improvement starts from a false baseline: healthy generated assets are reported invalid, the active bb-huge MCP is reported missing, and 35 broken links across seven materialized opencode skills are not reported at all.

## Reproduction and evidence
1. `python3 scripts/harness_doctor.py --json` reports 60 generated `.opencode/skills/*` paths as shadows even though both harness sync checks pass.
2. The same command reports `opencode_mcp.status=missing_or_mismatched`, while `.opencode/config.toml` defines the project server and `opencode mcp list` reports `bb-huge` enabled.
3. Resolving relative `../*/SKILL.md` links in `.opencode/skills/*/SKILL.md` finds 35 missing targets across seven skills; 13 targets exist canonically but were not materialized and 22 target names do not exist canonically.
4. Expected: one trustworthy health verdict over effective provider configuration and reachable generated assets. Actual: two false failures and one unreported failure class.

## Proposed change
Update the doctor to distinguish intentional generated provider skills from duplicate discovery roots, inspect the project opencode config before the optional global registration, and validate materialized skill links. Repair or remove broken canonical links separately, then regenerate both harnesses.

## Acceptance checks
- [ ] Doctor reports generated OpenCode skills healthy when inventories match the generator.
- [ ] Doctor recognizes the effective project-scoped bb-huge MCP and labels optional global registration separately.
- [ ] Doctor lists every unresolved materialized skill link with its source and target.
- [ ] All reported materialized skill links resolve after canonical fixes and regeneration.
- [ ] OpenCode parity checks pass.

## Progress
- 2026-09-16: Report created from live doctor, MCP-list, sync, and link-resolution evidence. Next: operator review and ship priority.
