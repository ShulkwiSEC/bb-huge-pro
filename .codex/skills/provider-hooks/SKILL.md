---
name: provider-hooks
description: Create, update, or review small deterministic repository hooks across Claude Code, Codex, OpenCode, and GitHub Copilot CLI using each provider's native mechanism.
---

# Provider Hooks

Keep one behavioral contract, implemented through each provider's native
lifecycle. A Markdown rule is not an executable hook.

## Repository contract

- `.claude/` is the hand-authored source.
- Never hand-edit generated `.codex/hooks/` or `.opencode/plugins/`.
- Never hand-edit generated Copilot files under `.github/agents/`, `.github/hooks/`,
  `.github/mcp.json`, or `.github/copilot-instructions.md`.
- Regenerate every provider adapter with `python scripts/sync_harness.py`.
- Preserve provider identity: `claude`, `codex`, `opencode`, or `copilot`.

## Hook admission test

Add a hook only when it is deterministic, local, fast, idempotent, and receives
every fact required for its decision. Keep policy and reasoning in rules. Put
authoritative side effects in the portal/API or an explicit CLI command.

Hooks must not:

- infer mission state from chat or compatibility files;
- inject hunting directions or force continuation;
- repeat side effects already owned by the API;
- call the network or launch nested agents; or
- turn a successful portal mutation into a failure.

Native Goal mode owns continuation. `PROGRESS.md` is the compact, human-readable
execution state, and `bb-context assemble` builds explicit bounded task packets.
Flask owns workspace mirror refresh after API mutations.

## Native implementations

- Claude Code: register command hooks in `.claude/settings.json`.
  Canonical scripts live in `.claude/hooks/` and use `${CLAUDE_PROJECT_DIR}`.
- Codex: generate `.codex/config.toml` with `[features] hooks=true`; generated
  scripts live in `.codex/hooks/` and resolve from `git rev-parse --show-toplevel`.
- OpenCode: generate an ESM plugin under `.opencode/plugins/` with native flat
  exports such as `tool.execute.before`.
- Copilot CLI: generate JSON hook definitions under `.github/hooks/`; native
  `preToolUse` command hooks receive structured tool input and may deny a call.

## Write guards

Parse the provider's real structured-write payload. Fail closed only for known
protected paths, write diagnostics to stderr, and use the provider's documented
blocking mechanism. Do not claim coverage for arbitrary shell commands.

The canonical guard blocks generated `.codex/`, `.opencode/`, and Copilot
`.github/` harness paths, `.env*`, and `secrets.md`, while allowing edits to
canonical `.claude/` sources.

## Validation gate

Run all sync generators with `--check`, the focused hook/parity tests,
compilation, and `git diff --check`. Exercise one allowed and one blocked write
for every provider adapter. Validate native discovery with installed providers
where available and document any provider that could not be exercised.
