---
type: architecture
status: current
tags: [workspace, current-work]
---

# Program workspaces

A program has an immutable `workspace_slug`. Its local directory contains a
generated `opencode.md`, optional operator-owned `opencode.local.md`, shared
`.opencode` and `.mcp.json` symlinks, shared `memory` and `graphify-out` symlinks,
and a compact `PROGRESS.md`. The `bb-context` command builds bounded task
handoffs from that state and explicitly retrieved Portal/Memory excerpts. The shared links keep
Graphify queries and durable-note updates working when an agent starts inside
`programs/<slug>` instead of the repository root.

Private scope, policy, recon, evidence, reports, and credentials stay within
that ignored workspace or the portal. Promote only reusable, sanitized lessons
to [[programs]] or the shared maps.

See [[knowledge-capture]] and [[hunt-lifecycle]].
