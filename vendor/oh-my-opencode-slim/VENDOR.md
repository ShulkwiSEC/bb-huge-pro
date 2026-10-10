# Vendored subset: oh-my-opencode-slim

- **Origin**: https://github.com/alvinunreal/oh-my-opencode-slim
- **Commit**: `43791019a2618566ac904776178b93b1e173e2c7` (2026-10-09, "perf(council): first-hit injection + terse block + 5-language triggers (#1497)")
- **License**: MIT (c) 2025 — see `LICENSE` in this directory, copied verbatim.
- **Fetched**: 2026-10-10, via `git clone --depth 1` of the upstream repo.

## What's here and why

Only `src/agents/*` — the six specialist-role prompts/permissions and the
council/orchestrator helper types that `.opencode/agent/{explorer,librarian,
oracle,designer,fixer,observer}.md` were adapted from (see
`documentations/system/21-opencode-persona-roster.md`). Kept for attribution
and so a future diff against upstream is possible without re-cloning.

Not vendored, deliberately: the companion Rust desktop app (`companion/`),
marketing assets (`img/`, multi-language READMEs), the TUI, the plugin
marketplace system, MCP servers, and build tooling (`package.json` scripts,
`bun.lock`, `biome.json`). None of that is bug-bounty-relevant; it's the
general-purpose coding-assistant product surface around the six prompts we
actually needed. `package.json` is included only for name/version/license
metadata, not to build anything from it.

## Reference-only, not buildable

These `.ts` files are read as reference source, never compiled or executed —
no `node_modules`, no lockfile, no build step included. Several files import
siblings this subset doesn't carry (`../config`, `../v2/adapters`,
`../config/runtime`, `@opencode-ai/sdk/v2`); that's expected and fine for a
documentation-purpose excerpt.

## Adapted vs. copied

`role-prompts.ts` + `role-definitions.ts` + `role-routing.ts` +
`permissions.ts` were read in full and adapted (persona identity re-skinned
toward security engineering, reasoning pattern and permission posture kept)
into `.opencode/agent/*.md`. `orchestrator.ts`, `council.ts`, `councillor.ts`,
`council-agents.ts` were read for the `AgentDefinition`/`resolvePrompt` types
and the council pattern, but were **not** ported — bb-huge already owns
orchestration (`.opencode/modes/bb-huge.md`) and the 3-perspective poll
(`.opencode/rules/brainstorm-poll.md`) covers the same need council solves.
