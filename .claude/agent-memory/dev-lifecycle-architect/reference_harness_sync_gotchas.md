---
name: harness-sync-gotchas
description: Non-obvious failure modes hit while editing .claude/ docs/agents and running scripts/sync_harness.py — byte-parity-constrained files, full-tree-only regen, and the agent-frontmatter contract both generators enforce.
metadata:
  type: reference
---

Three gotchas found 2026-10-11 while editing `.claude/skills/vulnerability-evaluation/*`
and `.claude/references/vulnerability-evaluation.md`:

1. **Some shared reference docs are byte-parity-constrained across providers, not just
   path-rewritten.** `tests/test_vuln_eval_parity.py::test_provider_contracts_are_generated_from_identical_canonical_bytes`
   asserts `.claude/references/vulnerability-evaluation.md` is byte-IDENTICAL to its
   `.codex/`/`.opencode/` copies — unlike most docs, which get `.claude/` rewritten to
   `.codex/`/`.opencode/` per provider (only `harness-integrity.md` is the *named*
   byte-for-byte exemption in the sync scripts themselves). Adding a literal
   `.claude/skills/...`-style path reference inside this file breaks that invariant the
   moment the generator rewrites it per-provider. Fix: phrase cross-references without
   the `.claude/`-prefixed path (e.g. "the `<skill>` skill's `references/foo.md`"
   instead of "`.claude/skills/<skill>/references/foo.md`"). Worth checking any file a
   parity test names explicitly before adding a path inside it.

2. **`scripts/sync_codex_harness.py`/`sync_opencode_harness.py` only do a full-tree
   regenerate — there is no scoped/partial sync.** Running either after editing one
   skill will also pick up (and in this repo's case as of 2026-10-11, print as newly
   written/deleted) ANY other drift between `.claude/` and `.codex/`/`.opencode/` that
   predates your change, however unrelated. To keep a commit scoped to your actual
   edit, run the sync, then `git add` only the paths you touched — the rest sits as
   uncommitted working-tree changes you can leave or flag separately, UNLESS a
   pre-commit hook runs `tests/test_harness_parity.py` (it does on this repo), in which
   case you can't commit at all until the whole tree is non-stale — see #3.

3. **Every `.claude/agents/*.md` file (not just ones in `coordinators.json`) is globbed
   by both generators and must carry valid frontmatter, or `--check` fails for
   everyone.** Required: `name:` (must equal the filename stem) and a non-empty
   `description:`. If the agent also needs `tools:`, the line matters mechanically for
   OpenCode: `sync_opencode_harness.py::_rewrite_agent`'s `_AGENT_TOOLS_RE.sub(...)`
   only inserts the generated `mode: subagent\npermission:\n  "*": deny\n...` block by
   replacing an existing `tools:` line — no `tools:` line means `.sub()` is a no-op and
   the whole mode/permission block silently never gets written, failing
   `_validation_problems`'s regex check with "invalid agent frontmatter". A coordinator
   agent file with zero frontmatter at all (missing `name`/`description`) hits the
   Codex side first ("invalid native agent role") since `description` there is only
   ever pulled from the frontmatter block.

See [[reference_opencode_agent_singular_discovery_dir]] for the separate
`.opencode/agent/` (singular) vs `.opencode/agents/` (plural, generated) distinction —
different mechanism, don't conflate the two.
