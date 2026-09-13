# Program workspaces

`bb-huge` creates one local workspace per portal program at
`programs/<workspace_slug>/`. Workspaces contain private scope, evidence, reports,
and continuity state, so Git ignores them.

Each workspace is initialized as an independent native Git repository and receives a shared
`bb-continuity` CLI plus `.claude`, `.codex`, `.opencode`, `.mcp.json`,
`memory`, and `graphify-out` symlinks, a managed `CLAUDE.md`, a preserved
`CLAUDE.local.md`, `.bb-continuity/`, `.bb-hunt-progress`, and an append-only
`.bb-hunt-progress.jsonl` compatibility ledger. `.bb-continuity/HEAD` points to
the immutable, concurrency-protected cursor; the progress view carries mission state,
success criteria, active ownership, completed task keys, and the next action so
any of the three providers can resume without replaying work.

Use `./bb-continuity status`, `./bb-continuity log --oneline`, `./bb-continuity add
--state <state.json>`, and `./bb-continuity commit --actor <provider> --message <reason>`.
Continuity commits version execution state. Native Git versions reports, evidence, policy, and other
workspace artifacts; agents never create Git commits without explicit operator authorization.
