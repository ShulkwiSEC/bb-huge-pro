# Program workspaces

`bb-huge` creates one local workspace per portal program at
`programs/<workspace_slug>/`. Workspaces contain private scope, evidence, reports,
and a compact `PROGRESS.md` execution summary, so Git ignores them.

Each workspace is initialized as an independent native Git repository and receives
`.claude`, `.codex`, `.opencode`, `.github`, `.mcp.json`, `memory`, and
`graphify-out` links; a managed `CLAUDE.md`, `AGENTS.md`, and Copilot-specific
`COPILOT.md` bootstrap; a preserved `CLAUDE.local.md`; and a `PROGRESS.md` file.
`CONTEXT.md` (when present) or the legacy `CLAUDE.md` carries the authoritative
program scope. `COPILOT.md` only routes Copilot into that context and its native
profiles. `PROGRESS.md` holds only the active goal, completed work, decisions,
open questions, blockers, next action, and critical references.

For a focused task handoff, run `./bb-context assemble --task "<task>"` and
provide only the required, explicitly retrieved Portal or Memory sources with
`--source <kind>:<reference>=<file>`. The assembler ranks and trims those sources
to the token budget; it does not retrieve records or preserve transcripts. Native
Git versions reports, evidence, policy, and other workspace artifacts; agents
never create Git commits without explicit operator authorization.
