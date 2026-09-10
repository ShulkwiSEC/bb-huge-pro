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

**Highest-value example — the priority gap** ([06](06-goals-and-prompts.md)): add `priority`
(`hot|warm|cold`) + `rationale` to `Observation`; migration; surface via `bb_log_observation`/
`bb_update_observation` + `bb_get_next_work_item` ordering; test that the queue returns `hot` first.

## Add an MCP tool
Thin wrapper in `mcp_server.py` calling one REST endpoint; register in the tool list/dispatch; log
to `mcp_server.log` only; never add logic here. One tool ↔ one endpoint. Update
[04-components.md](04-components.md) catalog.

## Add a hunting specialist agent
1. `.claude/agents/<name>.md` (frontmatter: `name`, `description`, `tools`, `memory: project`).
2. Register in `.claude/coordinators.json`.
3. Give it the minimum task-scoped tools; document its handoff in the SOP.
4. Reference it from [01-architecture.md](01-architecture.md) + [03-workflows.md](03-workflows.md).
(System-build agents — dev/deploy/UX — are **not** in `coordinators.json`; they're referenced from
this doc set.)

## Add a memory purpose folder
Extend the taxonomy in `memory/` per [05-memory.md](05-memory.md) — **never a second root**.
Add notes, `memory/rebuild.sh`, confirm retrieval with `graphify query`. Update `.claude/rules/memory.md`.

## Add a platform (e.g. a new bug-bounty host)
1. Report style reference under `.claude/references/` or `memory/platforms/`.
2. Scope/policy normalization in the onboarding path.
3. If it has an API/MCP (like `bbsa`), wire the read/draft tools; keep submission operator-gated.
Update `.claude/rules/reporting.md` and re-dispatch affected stored reports (report queue).

## Add an SDK backend (Codex / OpenCode) **[design]**
1. `providers/<name>.py` adapter (option shape + event normalization) behind a shared runtime
   ([07-sdk-harness.md](07-sdk-harness.md)).
2. Build `scripts/sync_<name>_harness.py` to generate `.<name>/` from canonical `.claude/` (path +
   frontmatter rewrites) and a `--check` mode; run it in the validation gate.
3. Map its session/thread + MCP wiring per the [sdk-references](../sdk-references/README.md).

## Change a behavior rule
Canonical file in `.claude/rules/`; sync to `.codex/`/`.opencode/` when those exist; run both
`--check`s. A format/rule change that affects stored reports **creates a report review queue** —
dispatch `report-writer` across the full set (don't treat editing the rule as updating the reports).

## Upgrade the memory model or goal stack
The cognitive-purpose re-cut ([05](05-memory.md)) and the goal-stack files ([06](06-goals-and-prompts.md))
are additive: introduce the new folders/files, migrate content incrementally, keep the old domain
folders valid. Rebuild the graph; verify retrieval.

## Anti-patterns (don't)
- Don't add a new dependency for what a few lines do (`requirements.txt` is deliberately tiny).
- Don't put logic in `mcp_server.py` or persistence in the web UI layer.
- Don't drop columns (migrations are additive-only — the rollback contract in [09](09-deployment.md)
  depends on it).
- Don't create a second memory/doc root. Extend the existing one.
