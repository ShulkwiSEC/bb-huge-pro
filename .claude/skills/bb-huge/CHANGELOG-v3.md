# bb-huge v3 redesign changelog

## Why this redesign

The prior bundle had strong material but a weak instruction hierarchy: `SKILL.md` mixed portal
secretary duties, mission persistence, compliance, field dispatch, tool docs, and hunting strategy;
several references contradicted each other; and critical behavior depended on external rule/agent
files that were not present in the ZIP.

## Major changes

- Rebuilt `SKILL.md` as a compact decision kernel around
  `scope → model → hypothesis → experiment → evidence → decision`.
- Replaced terminal “find a high/critical” persistence language with branch-level persistence that
  cannot expand scope or override program/platform constraints.
- Added a self-contained operating contract with scope, non-destructive proof, data minimization,
  rate-limit/policy, operator-gate, and scanner-evidence rules.
- Added `references/hunt-engine.md` for ranking, minimal experiments, result interpretation, and
  promotion quality gates.
- Added `references/hypothesis-recipes.md` so external/community prompt ideas become callable
  reasoning recipes inside bb-huge rather than detached workflows/personas.
- Upgraded `context/HUNTING_CORE.md` to v3 and aligned it with early hypothesis testing.
- Added `tests/pressure-scenarios.md` with ten acceptance cases for future model-level RED/GREEN
  testing.
- Added `scripts/validate-skill.py` for deterministic package/frontmatter/reference regression
  checks.
- Added `references/research-synthesis.md` with source provenance and explicit note that live web
  research was unavailable during this build.

## Compatibility

Existing scripts, portal references, report templates, field methodologies, playbooks, and bundled
community-agent material remain in place. The redesigned `SKILL.md` routes to them progressively,
so current portal/MCP integrations are preserved while critical hunt behavior no longer depends on
missing external rule files.
