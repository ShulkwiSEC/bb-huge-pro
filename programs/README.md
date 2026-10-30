# Program workspaces

`bb-huge` creates one local workspace per portal program at
`programs/<workspace_slug>/`. Workspaces contain private scope, evidence, reports,
and a compact `PROGRESS.md` execution summary, so Git ignores them.

Each workspace receives `.opencode`, `.opencode`, `.opencode`, `.agents`, `.mcp.json`,
`memory`, and `graphify-out` links; managed `opencode.md` and `AGENTS.md`
bootstraps; a preserved `opencode.local.md`; and a `PROGRESS.md` file. It is plain
files, not a Git repository.
`CONTEXT.md` (when present) or the legacy `opencode.md` carries the authoritative
program scope. `PROGRESS.md` holds only the active goal, completed work, decisions,
open questions, blockers, next action, and critical references.

For a focused task handoff, run `./bb-context assemble --task "<task>"` and
provide only the required, explicitly retrieved Portal or Memory sources with
`--source <kind>:<reference>=<file>`. The assembler ranks and trims those sources
to the token budget; it does not retrieve records or preserve transcripts. Agents
never create Git commits without explicit operator authorization.
