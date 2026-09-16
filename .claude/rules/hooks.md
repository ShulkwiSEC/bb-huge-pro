# Hook Composition

Only the hooks listed under **Implemented native hooks** fire automatically.
Scope, identity, rate, evidence, confidence, and dead-end handling remain agent
policy plus portal/API validation unless a provider-native hook is added later.

When creating, changing, or reviewing hooks, load
`.claude/skills/provider-hooks/SKILL.md` (Codex uses its generated
`.codex/skills/provider-hooks/SKILL.md`). It defines the native Claude, Codex,
and OpenCode implementations, canonical-source boundary, and validation gate.

## Implemented native hooks

**Write guard (pre-tool)** — fires before provider file-write tools and blocks
writes to generated harness paths, secrets, and other protected files.

**Workspace mirror sync (post-tool)** — fires after a successful mutating bb-huge MCP tool:
- Detect the program ID from the tool payload/result or the active program workspace.
- Run `bb workspace sync --program <id> --json` through the canonical provider adapter.
- Keep the hook silent and best-effort; the portal transaction remains authoritative.
- Never copy secrets, raw tool output, or credentials into generated mirrors.

**Stop / session end** — fires when a turn or session terminates:
- Checkpoint durable progress to portal
- Renew claims that remain actively owned; release failed or abandoned claims
- Update continuity files
- Run `memory/rebuild.sh` if notes changed
- On Codex `Stop`, return a native continuation decision once when durable state
  is non-terminal and contains a concrete next action.

**Before compact** — fires before context compaction:
- Persist the execution cursor required by `memory.md`
- Record the terminal/checkpoint state and one resumable next action
- Verify every active task key is either renewed, completed, or released

## Policy responsibilities that are not hooks

Agents must still enforce target scope and rate limits before requests, use their
own provider identity for portal mutations, and persist evidence, confidence, and
dead ends through the portal/continuity workflow. Do not describe these checks as
automatic hook enforcement. Portal/API authorization remains the authoritative
mutation boundary.

## Provider-native write guard

The canonical write boundary is implemented in each provider's native hook system:

- Claude uses `.claude/settings.json` `PreToolUse` and executable scripts under `.claude/hooks/`.
- Claude also registers `PostToolUse` for `mcp__bb-huge__*` mutations.
- Codex enables `[features].hooks`, registers `PreToolUse` and `PostToolUse` in generated `.codex/config.toml`, and
  runs generated `.codex/hooks/` scripts resolved from the Git root.
- OpenCode auto-loads `.opencode/plugins/bb-huge-write-guard.js`, which exports the native flat
  `"tool.execute.before"` and `"tool.execute.after"` hooks.

The shared post-tool implementation is `.claude/hooks/provider_workspace_sync.py`; it is copied
to `.codex/hooks/` and invoked by the OpenCode plugin. Edit only the canonical source and run both
sync generators after changes.

All three allow edits to canonical `.claude/` sources, but reject generated provider rules/agents,
`.env` files, and program `secrets.md`. Keep the guard fast, deterministic, and fail-closed only for
known protected paths; it must not replace the portal's scope, identity, or claim enforcement.

Claude and Codex also checkpoint `.bb-continuity/` on pre-compaction and stop. A Codex Stop hook
must emit JSON; active state returns `decision: block` so Codex creates a continuation prompt,
while terminal state returns `{}`. The hook allows at most three continuation prompts to prevent
a hook-only infinite loop; native Goal mode supplies long-running continuation for an explicit terminal objective. OpenCode uses
`"experimental.session.compacting"` before compaction and the `session.compacted`/`session.idle`
events. Lifecycle checkpoint hooks are best-effort and never
invent a new objective; they snapshot the current structured state or migrated progress view. A
concurrent `HEAD` change is reported and skipped so a stop hook cannot overwrite or loop.
When `.bb-worktree.json` exists, checkpoint its worker ref instead. A worker hook never advances
aggregate `HEAD` or rewrites the canonical program workspace.
