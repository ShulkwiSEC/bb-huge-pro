---
name: provider-hooks
description: Create, update, or review repository lifecycle hooks across Claude Code, Codex, and OpenCode using each provider's native hook mechanism. Use for write guards, continuity checkpoints, pre-tool gates, stop/compaction automation, or cross-provider hook parity.
---

# Provider Hooks

Keep one behavioral contract, but implement it through each provider's native lifecycle. Do not
pretend a Markdown rule is an executable hook.

## Repository contract

- `.claude/` is the hand-authored source. Edit Claude hooks and canonical shared code there.
- Never hand-edit generated `.codex/hooks/` or `.opencode/plugins/`.
- Regenerate with `python scripts/sync_codex_harness.py` and
  `python scripts/sync_opencode_harness.py`.
- Keep policy and reasoning in rules. Hooks enforce small deterministic boundaries and persist
  already-known state; they must not invent scope, mission state, claims, or evidence.
- Preserve provider identity: `claude`, `codex`, or `opencode`.

## Native implementations

- Claude Code: register command hooks in `.claude/settings.json`. Use
  `${CLAUDE_PROJECT_DIR}` for repository paths. Canonical scripts live in `.claude/hooks/`.
- Codex: generate `.codex/config.toml` with `[features] hooks=true` and native hook tables.
  Resolve repository scripts from `git rev-parse --show-toplevel`; generated scripts live in
  `.codex/hooks/`.
- OpenCode: generate an ESM plugin under `.opencode/plugins/`, which OpenCode auto-discovers.
  Use flat native exports such as `tool.execute.before`, `tool.execute.after`, `experimental.session.compacting`, and
  `event` handlers for `session.compacted` or `session.idle`.

Official references: [Claude hooks](https://code.claude.com/docs/en/hooks),
[Codex hooks](https://learn.chatgpt.com/docs/hooks), and
[OpenCode plugins](https://opencode.ai/docs/plugins/). Re-check them when provider versions or
event schemas may have changed.

## Implementation discipline

1. Inspect the provider versions, existing hook registrations, generators, and tests before editing.
2. Put shared deterministic Python behavior in `.claude/hooks/`; keep provider adapters thin.
3. For pre-tool guards, parse the provider's real input schema, fail closed only for known protected
   actions, write diagnostics to stderr, and use the provider's documented blocking mechanism.
4. For lifecycle checkpoints, locate the nearest `.bb-continuity/`, preserve the current complete
 state, and use compare-and-swap. Treat checkpoint automation as best-effort so a hook failure does
 not forge progress or corrupt provider protocol output.
5. For post-tool workspace sync, match only mutating `mcp__bb-huge__*`/`bb_*` tools, recover the
   program ID from payload/result or the active workspace, and invoke the canonical CLI silently.
   The hook is a mirror convenience; the portal remains authoritative and hook failure must not
   change the tool result.
6. Do not embed secrets, accept them in command flags, or log raw tool payloads.

## Validation gate

Run both sync generators with `--check`, the hook/continuity tests, compilation, and
`git diff --check`. Then validate native discovery with the installed provider where available:
`codex doctor --json`, `opencode debug config`, and Claude's settings/doctor command. Exercise one
allowed input and one blocked input for each write guard, plus one lifecycle event that advances a
test continuity store. Document any provider unavailable for real acceptance testing.
