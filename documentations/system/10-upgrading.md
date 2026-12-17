---
title: "10 — Upgrading & extension points"
tags:
  - Operations
---

# 10 — Upgrading & extension points

Every place the system is designed to grow, and the smallest correct way to grow it. Follow the
[08-development-lifecycle.md](08-development-lifecycle.md) loop for each. Owner:
`dev-lifecycle-architect`.

## Add a field or model
1. `app/models.py`: add the column/model + update `to_dict()` + any enum-constant list + color map.
2. `app/migrations.py`: add a migration function (additive; runs on startup). **Required** —
   `db.create_all()` won't alter existing tables.
3. Expose it: add/extend the REST endpoint in `app/routes/api.py`, then the MCP wrapper.
4. Test (`tests/test_api.py` pattern: fresh app + temp DB per test). Doc + CHANGELOG + memory.

Example: when adding a field, surface it through the REST and MCP paths and test its queue or
lifecycle behavior, not only serialization.

## Add an MCP tool
Thin wrapper in `mcp_server.py` calling one REST endpoint; register in the tool list/dispatch; log
to `mcp_server.log` only; never add logic here. One tool ↔ one endpoint. Update
[04-components.md](04-components.md) catalog.

## Add a hunting specialist agent
1. `.opencode/agents/<name>.md` (frontmatter: `name`, `description`, `tools`, `memory: project`).
2. Register in `.opencode/coordinators.json`.
3. Give it the minimum task-scoped tools; document its handoff in the SOP.
4. Reference it from [01-architecture.md](01-architecture.md) + [03-workflows.md](03-workflows.md).
(System-build agents — dev/deploy/UX — are **not** in `coordinators.json`; they're referenced from
this doc set.)

Lifecycle decision specialists must remain thin adapters to `app/services/vuln_eval.py`;
never duplicate scope, evidence-profile, severity, or transition rules in a provider prompt.

## Add a memory purpose folder
Extend the taxonomy in `memory/` per [05-memory.md](05-memory.md) — **never a second root**.
Add notes, `memory/rebuild.sh`, confirm retrieval with `graphify query`. Update `.opencode/rules/memory.md`.

## Add a platform (e.g. a new bug-bounty host)
1. Report style reference under `.opencode/references/` or `memory/platforms/`.
2. Scope/policy normalization in the onboarding path.
3. If it has an API/MCP (like `bbsa`), wire the read/draft tools; keep submission operator-gated.
Update `.opencode/rules/reporting.md` and re-dispatch affected stored reports (report queue).

## Change a behavior rule
Canonical file in `.opencode/rules/`; sync to `.opencode/`/`.opencode/` when those exist; run both
`--check`s. A format/rule change that affects stored reports **creates a report review queue** —
dispatch `report-writer` across the full set (don't treat editing the rule as updating the reports).

Regenerate and verify with:
```bash
python scripts/sync_opencode_harness.py
python scripts/sync_opencode_harness.py
python scripts/sync_opencode_harness.py --check
python scripts/sync_opencode_harness.py --check
python scripts/harness_doctor.py --json
```
The generators own only their declared generated paths; provider config stays
provider-owned. opencode MCP registration is an explicit global operation via
`--install-opencode-mcp`, with `--remove-opencode-mcp` as rollback.

## Upgrade the memory model
The cognitive-purpose re-cut ([05](05-memory.md)) is additive: introduce new folders, migrate
content incrementally, and keep the old domain folders valid. Rebuild the graph; verify retrieval.

## Anti-patterns (don't)
- Don't add a new dependency for what a few lines do (`requirements.txt` is deliberately tiny).
- Don't put logic in `mcp_server.py` or persistence in the web UI layer.
- Don't drop columns (migrations are additive-only — the rollback contract in [09](09-deployment.md)
  depends on it).
- Don't create a second memory/doc root. Extend the existing one.
