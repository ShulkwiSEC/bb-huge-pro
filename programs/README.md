# Program workspaces

`bb-huge` creates one local workspace per portal program at
`programs/<workspace_slug>/`. Workspaces contain private scope, evidence, reports,
and continuity state, so Git ignores them.

Each workspace receives shared `.claude` and `.mcp.json` symlinks, a managed
`CLAUDE.md`, a preserved `CLAUDE.local.md`, `.bb-hunt-progress`, and an
append-only `.bb-hunt-progress.jsonl` ledger.
