---
name: reference_harness_integrity
description: "Each provider harness (claude/codex/opencode) is fully independent — never borrow another's namespace"
metadata: 
  node_type: memory
  type: reference
  originSessionId: 95334230-ec19-4060-9782-cc4a27733a7a
  modified: 2026-09-15T20:41:39.442Z
---

Harness integrity enforced 2026-09-15 (commit 6ea899c), rule at
`.claude/rules/harness-integrity.md`. Each backend uses ONLY its own namespace at
runtime — Claude `.claude/`, Codex `.codex/`, OpenCode `.opencode/` — never borrows
another provider's rules/skills/references/hooks or tool naming. Each agent has its
own distinct personality, possessions, status, and tools.

- `.claude/` is the single hand-authored SOURCE (editing there is expected/fine).
  `.codex/` and `.opencode/` are independent regenerated copies with operational
  `.claude/...` paths rewritten to their own. Run `scripts/sync_harness.py` after
  editing any `.claude/` rule/agent/skill/reference/hook.
- OpenCode used to have NO skills/hooks and loaded `.claude/skills/bb-huge/SKILL.md`
  + ran `.claude/hooks/...` — fixed: `sync_opencode_harness.py` now regenerates its
  own `.opencode/skills` (curated, shared with Codex via `_kept_skills`), `hooks/`,
  `references/`, and rewrites all runtime `.claude/` refs. `--check` has a
  leak-detector that fails if a generated file loads another provider's harness.
- `harness-integrity.md` is copied BYTE-FOR-BYTE to `.codex/`/`.opencode/` (it names
  every provider dir by design — the one documented rewrite exception).
- Shared hooks resolve their OWN namespace's bb.py via `Path(__file__).parents[1]`.
- Legit remaining `.claude/` mentions in generated dirs: write-guard marker loop
  (guards all namespaces), protected-dir docstrings, canonical-source "edit-here"
  descriptions — NOT runtime loads. Verify with the generator `--check`.
