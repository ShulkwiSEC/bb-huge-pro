---
name: provider-hooks
description: Create, update, or review small deterministic repository hooks across Claude Code, Codex, and OpenCode using each provider's native mechanism.
metadata:
  provenance: self-improving-skills

---
# Provider Hooks

Keep one behavioral contract, implemented through each provider's native
lifecycle. A Markdown rule is not an executable hook.

## Repository contract

- `.claude/`, `.codex/`, and `.opencode/` are three independently hand-authored
  harnesses — none generated from another (see
  `.claude/rules/harness-integrity.md`).
- Author a hook change three times, once per harness, in that harness's own
  native hook mechanism (see "Native implementations" below). Verify each
  copy actually runs for its own provider before treating the change as done.
- Preserve provider identity: `claude`, `codex`, or `opencode`.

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
  Hand-authored scripts live in `.claude/hooks/` and use `${CLAUDE_PROJECT_DIR}`.
- Codex: `.codex/config.toml` sets `[features] hooks=true`; hand-authored
  scripts live in `.codex/hooks/` and resolve from `git rev-parse --show-toplevel`.
- OpenCode: a hand-authored ESM plugin under `.opencode/plugins/` with native
  flat exports such as `tool.execute.before`.

## Write guards

Parse the provider's real structured-write payload. Fail closed only for known
protected paths, write diagnostics to stderr, and use the provider's documented
blocking mechanism. Do not claim coverage for arbitrary shell commands.

The canonical guard blocks only `.env*` and `secrets.md` — every harness
directory is editable, since each is its own independently hand-authored
source, not a generated copy of another (see
`.claude/rules/harness-integrity.md`).

## Validation gate

Run the focused hook/parity tests, compilation, and `git diff --check` for each
of the three hand-authored copies. Exercise one allowed and one blocked write
for every provider adapter. Validate native discovery with installed providers
where available and document any provider that could not be exercised.
