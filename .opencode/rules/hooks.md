# Provider hooks

Hooks enforce small deterministic boundaries. They do not reason about a hunt,
choose work, persist inferred state, mirror portal data, or control whether a
provider may stop. The interactive provider session owns those decisions.

When creating, changing, or reviewing hooks, load
`.opencode/skills/provider-hooks/SKILL.md`. `.claude/`, `.codex/`, and `.opencode/`
are three independently hand-authored harnesses — a hook change is authored
three times, once per harness in its own native form, not regenerated (see
`.opencode/rules/harness-integrity.md`).

## Admission test

A hook exists only when all of these are true:

1. Its input contains every fact needed for the decision.
2. The same input always produces the same result.
3. It finishes locally and quickly without network access or nested agents.
4. Re-running it is harmless.
5. Failure cannot forge mission progress or change a successful portal result.

Anything that fails this test belongs in the portal/API, an explicit CLI command,
or provider reasoning.

## Implemented hook

**Knowledge surface** injects a compact SessionStart summary of ingested
knowledge bases plus the current script-library like/dislike counts and rating
command. It reads local generated state only, fails open, and never rates a
method on the agent's behalf. Cross-provider behavior remains enforced by the
shared memory rule and `script-library` skill.

**Structured write guard** blocks provider file-write tools from modifying
`.env` files and `secrets.md` files. All three harnesses are independently
hand-authored (see `.opencode/rules/harness-integrity.md`), so no harness
directory is blocked — the guard's only remaining job is secrets. Claude and
Codex invoke their own copy of `provider_write_guard.py` through native
pre-tool hooks. The OpenCode plugin (`.opencode/plugins/bb-huge-write-guard.js`)
implements the same secrets-only check directly, natively.

The guard covers structured write tools only. It is not advertised as a shell
sandbox; provider permissions and repository rules govern shell commands.

## Deliberately not hooks

- **Continuation:** native Goal mode owns long-running continuation. A Stop hook
  must not inject a next action or reject a provider's final response.
- **Current Work State:** the session updates `PROGRESS.md` with the concise
  observed work state at meaningful milestones and before compaction, handoff, or
  yield. `bb-context assemble` builds bounded task packets from explicitly
  retrieved relevant sources.
- **Workspace mirrors:** Flask refreshes DB-to-filesystem mirrors in
  `app.__init__.refresh_workspace_after_api_mutation` in the same API process.
- **Scope, identity, claims, and evidence:** agent policy plus portal/API
  validation remain authoritative.

This separation keeps hooks silent on the successful path and prevents stale
filesystem text from steering live hunting.
