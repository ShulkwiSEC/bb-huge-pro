---
type: architecture
status: current
tags: [workspace, continuity]
---

# Program workspaces

A program has an immutable `workspace_slug`. Its local directory contains a
generated `CLAUDE.md`, optional operator-owned `CLAUDE.local.md`, shared
`.claude` and `.mcp.json` symlinks, shared `memory` and `graphify-out` symlinks,
`.bb-hunt-progress`, and `.bb-hunt-progress.jsonl`. The shared links keep
Graphify queries and durable-note updates working when an agent starts inside
`programs/<slug>` instead of the repository root.

Private scope, policy, recon, evidence, reports, and credentials stay within
that ignored workspace or the portal. Promote only reusable, sanitized lessons
to [[programs]] or the shared maps.

See [[knowledge-capture]] and [[hunt-lifecycle]].
