# Vendored subset: oh-my-opencode-slim

- **Origin**: https://github.com/alvinunreal/oh-my-opencode-slim
- **Commit**: `43791019a2618566ac904776178b93b1e173e2c7` (2026-10-09, "perf(council): first-hit injection + terse block + 5-language triggers (#1497)")
- **License**: MIT (c) 2025 — see `LICENSE` in this directory, copied verbatim.
- **Fetched**: 2026-10-10, via `git clone --depth 1` of the upstream repo.
- **Baseline-role audit (per the operator's "inspect before changing" instruction)**:
  at this commit, `src/agents/` defines exactly six specialist roles —
  `explorer`, `librarian`, `oracle`, `designer`, `fixer`, `observer` — plus a
  non-role `orchestrator`/`council`/`councillor`/`council-agents` dispatch
  layer. **No `Dreamer` role has ever existed in this repository, at any
  point in its history.** Unshallowed the clone to full history (2,922
  commits, tags `v2.2.4` through `v3.0.3`) and confirmed with both
  `git log --all -i --grep="dreamer"` (zero matching commit messages, any
  branch/tag) and `git log --all -i -S"dreamer"` (zero commits that ever
  added or removed that string, i.e. it was never even introduced and later
  deleted) — plus `grep -ril dreamer` over the full working tree, which also
  checked the companion desktop app's persona asset filenames
  (`council/designer/explorer/fixer/librarian/observer/oracle/orchestrator/
  question/unknown.{jpg,mp4}` — no `dreamer` asset either). The closest
  conceptual match for "creative hypothesis generation" is `oracle`
  (strategic advisor) or `observer` (open-ended visual analysis); neither is
  a literal match, and nothing was renamed or silently substituted for a
  role that was never upstream to begin with — see the role-mapping table in
  `documentations/system/21-opencode-persona-roster.md` for what was
  actually adapted.
- **`.gitignore` / `.git/info/exclude` audit**: checked the root
  `.gitignore`, `.git/info/exclude`, and `.opencode/.gitignore` for any rule
  that would swallow `vendor/`, `.opencode/agent/` (singular), or
  `.opencode/coordinators-local.json`. None exists (`.opencode/.gitignore`
  only excludes `node_modules/`, which is correct — this vendored subset
  deliberately carries no `node_modules`). Confirmed empirically with
  `git check-ignore -v` against every new path (no output = not ignored) and
  `git push --dry-run origin main` (reported `0e4a477..92ce500  main -> main`
  with no rejection) — i.e. the commit is push-ready; it was not actually
  pushed, since remote pushes need explicit operator authorization.

## What's here and why

Only `src/agents/*` — the six specialist-role prompts/permissions and the
council/orchestrator helper types that `.opencode/agent/{bb-explorer,bb-librarian,
bb-oracle,bb-designer,bb-fixer,bb-observer}.md` were adapted from (see
`documentations/system/21-opencode-persona-roster.md`). The adapted copies
carry a `bb-` prefix, deliberately NOT matching these upstream role names —
`oh-my-opencode-slim` is also installed as a real, live global OpenCode
plugin on this machine (`~/.config/opencode/`, outside this repo), which
registers its own unmodified agents under the bare names
(`explorer`/`librarian`/`oracle`/`designer`/`fixer`/`observer`/`orchestrator`).
A same-named project agent only overrides the fields it sets (prompt,
permission, description); anything it leaves unset — `model`/`variant` for
these five — fell through to that external plugin's preset config, an
untracked dependency this project's own git-tracking rule forbids. Renaming
removes the collision outright rather than patching it field by field.
`orchestrator` has no adapted counterpart (bb-huge fills that role under its
own name) and is disabled for this project directly in `.opencode/opencode.json`
(`agent.orchestrator.disable: true`). Kept for attribution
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
