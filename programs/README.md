# Program workspaces

`bb-huge` creates one local workspace per portal program at
`programs/<workspace_slug>/`. Workspaces contain private scope, evidence, reports,
and continuity state, so Git ignores them.

Each workspace receives shared `.claude`, `.codex`, `.opencode`, `.mcp.json`,
`memory`, and `graphify-out` symlinks, a managed `CLAUDE.md`, a preserved
`CLAUDE.local.md`, `.bb-hunt-progress`, and an append-only
`.bb-hunt-progress.jsonl` ledger. The progress cursor carries mission state,
success criteria, active ownership, completed task keys, and the next action so
any of the three providers can resume without replaying work.
