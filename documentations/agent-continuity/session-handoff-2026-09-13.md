# Continuity session handoff — 2026-09-13

Resume from root continuity `HEAD` (the exact current identifier is printed by
`scripts/bb-continuity status --json`), then read its immutable object. This note records the
human-readable boundary; `.bb-continuity/` remains the concurrency-protected cursor.

## Repository cursor

- Branch: `codex/agent-orchestration-state-loops`
- The continuity/hooks/workspace implementation is committed in the commit containing this note;
  resolve its exact identifier with `git rev-parse HEAD`.
- `GOAL.md` is an unrelated pre-existing deletion and `artifacts/mcp-eval/` is unrelated untracked
  work. Preserve both and do not stage them with this feature.

## Completed and validated

- Git-inspired `.bb-continuity/` objects, atomic `HEAD`, reflog, CAS writes, task refs, legacy-state
  migration, provider lifecycle checkpointing, and write guards are implemented.
- Real native hooks exist for Claude Code, Codex, and OpenCode. `.claude/` is canonical;
  `scripts/sync_codex_harness.py` and `scripts/sync_opencode_harness.py` generate provider outputs.
- `scripts/bb-continuity` is executable and supports `init`, `status`, `add`, `commit`, `log`,
  `show`, `verify`, JSON envelopes, semantic exit codes, stdin state, field selection, and dry runs.
- All 18 portal-backed program workspaces have an independent `.git/`, managed `.gitignore`,
  `bb-continuity` symlink, continuity store, updated `CLAUDE.md`, and merged `AGENTS.md` block.
  Workspace bootstrap never stages or Git-commits files.
- Canonical rules, provider contexts, initializer skill, system documentation, tests, and all
  generated Codex/OpenCode harness files were updated.
- The `provider-hooks` skill captures the three-provider native implementation and validation
  contract.

Last validation passed: full unit-test discovery, both harness sync checks, Python compilation,
`git diff --check`, CLI end-to-end stage/commit/conflict/verify tests, memory graph rebuild, and
18/18 workspace Git/CLI/continuity checks.

## Next action

Run `scripts/bb-continuity status --json`, inspect `git status --short`, re-run the focused checks,
then continue from the recorded next action. Exclude `GOAL.md` and `artifacts/mcp-eval/` from future
commits unless the operator separately identifies them as intended changes.

## Follow-up correction

Codex MCP startup from a nested program workspace initially failed because generated
`.codex/config.toml` used the cwd-relative `scripts/run_bb_huge_mcp.py`. The generator now emits its
absolute repository path. A raw MCP initialize request and `codex doctor --json` both pass from
`programs/nearpay`; this correction is not included in commit `aa1d110` yet.
