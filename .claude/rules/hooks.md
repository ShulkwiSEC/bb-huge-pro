# Hook Composition

Lifecycle hooks enforce rules at specific points — before and after actions.
These are not suggestions; they are enforcement gates that fire automatically.

When creating, changing, or reviewing hooks, load
`.claude/skills/provider-hooks/SKILL.md` (Codex uses its generated
`.codex/skills/provider-hooks/SKILL.md`). It defines the native Claude, Codex,
and OpenCode implementations, canonical-source boundary, and validation gate.

## Hook Tiers

### Tier 1: Pre-Tool Guards (before any tool execution)

**Scope Guard** — fires before every HTTP request, Bash command, or file write:
- Confirm the target is in the active program's `scope.yaml`
- Confirm the action is permitted by program policy
- Block and output `[SCOPE_VIOLATION]` if out-of-scope

**Identity Guard** — fires before every portal mutation:
- Confirm `claimed_by` matches the current session identity
- Confirm the action is permitted for this role (hunter ≠ reporter ≠ validator)
- Block unauthorized mutations

**Rate Guard** — fires before every HTTP request to a target:
- Check request count against program's stated rate limit
- Insert delay if approaching ceiling
- Log rate-limit interactions for the report

### Tier 2: Post-Tool Hooks (after tool execution)

**Workspace mirror sync** — fires after a successful mutating bb-huge MCP tool:
- Detect the program ID from the tool payload/result or the active program workspace.
- Run `bb workspace sync --program <id> --json` through the canonical provider adapter.
- Keep the hook silent and best-effort; the portal transaction remains authoritative.
- Never copy secrets, raw tool output, or credentials into generated mirrors.

**Evidence Collector** — fires after every tool that produces evidence:
- Capture the exact request/response pair
- Store to `programs/<slug>/recon/` or `programs/<slug>/findings/`
- Redact credentials and PII before storage
- Link evidence to the finding/observation ID

**Confidence Tracker** — fires after every signal interpretation:
- Record the confidence level (High/Medium/Low)
- Record the alternative explanations considered
- Log to the finding's reasoning trail

**Dead-End Recorder** — fires when a specialist outputs `[UNABLE_TO_RESOLVE]` or `[LOW_CONFIDENCE]`:
- Record what was tried and why it failed
- Store in the program's continuity file
- Prevent the next specialist from retrying the same dead end

### Tier 3: Session Hooks (session lifecycle)

**Session Start** — fires at session beginning:
- Load program brief, scope, policy
- Check Inbox for operator replies
- Load continuity files (prior observations, dead ends)
- Initialize the queue

**Stop / Session End** — fires when a turn or session terminates:
- Checkpoint durable progress to portal
- Renew claims that remain actively owned; release failed or abandoned claims
- Update continuity files
- Run `memory/rebuild.sh` if notes changed
- On Codex `Stop`, return a native continuation decision once when durable state
  is non-terminal and contains a concrete next action.

**Before Compact / Yield** — fires before context loss or a provider turn ends:
- Persist the execution cursor required by `memory.md`
- Record the terminal/checkpoint state and one resumable next action
- Verify every active task key is either renewed, completed, or released

## Hook Execution Order

```
1. Scope Guard → 2. Identity Guard → 3. Rate Guard
→ [TOOL EXECUTES]
→ 4. Evidence Collector → 5. Confidence Tracker → 6. Dead-End Recorder → 7. Workspace mirror sync
```

Session hooks fire at session boundaries, independent of tool execution.

## Hook Output

Every hook that blocks outputs a structured rejection:
```
HOOK: [scope_guard|identity_guard|rate_guard]
STATUS: BLOCKED
REASON: [specific reason]
ACTION: [what the agent should do instead]
```

Every hook that passes is silent — no output, no delay.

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
