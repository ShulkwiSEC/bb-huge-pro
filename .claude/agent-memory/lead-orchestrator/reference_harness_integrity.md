---
name: reference_harness_integrity
description: "Each provider harness (claude/codex/opencode) is fully independent — never borrow another's namespace"
metadata: 
  node_type: memory
  type: reference
  originSessionId: 95334230-ec19-4060-9782-cc4a27733a7a
  modified: 2026-10-26T15:13:21.800Z
---

Harness integrity enforced 2026-09-15 (commit 6ea899c), rule at
`.claude/rules/harness-integrity.md`. Each backend uses ONLY its own namespace at
runtime — Claude `.claude/`, Codex `.codex/`, OpenCode `.opencode/` — never borrows
another provider's rules/skills/references/hooks or tool naming. Each agent has its
own distinct personality, possessions, status, and tools.

- **UPDATED 2026-10-26, operator decision:** `.claude/`, `.codex/`, and
  `.opencode/` are now three independently hand-authored harnesses — none
  generated from another, no sync scripts used. A cross-cutting change
  (rule/agent/skill/hook) is authored three times by hand, once per harness,
  in that harness's own native format (Claude: `.md`+YAML; Codex:
  `.codex/agents/<role>.toml`; OpenCode: `.md`+YAML with OpenCode's own
  `mode`/`permission` fields). Goal (operator's words): "complete
  independence among harness so if we decided to remove any of them none of
  the rest will be effected."
- `scripts/sync_harness.py`/`sync_codex_harness.py`/`sync_opencode_harness.py`/
  `sync_agents.py` are DEPRECATED — do not run them; they would overwrite
  hand-authored `.codex/`/`.opencode/` content with stale regenerated output.
  Kept only for reference (e.g. the TOML-generation recipe for a new Codex
  agent file).
- The **structured write guard** (`provider_write_guard.py` ×3 copies +
  `.opencode/plugins/bb-huge-write-guard.js`) no longer blocks any harness
  directory — it only blocks `.env*`/`secrets.md` now. The old
  generated-dir block was removed in the same change.
- `harness-integrity.md` is still maintained byte-identical across all three
  `rules/` dirs, now by hand on every edit, not by a sync script.
- `tests/test_harness_parity.py` was rewritten to assert independence
  directly (file exists/parses per harness, no cross-harness path leakage)
  instead of asserting "matches generator output." `test_generated_harnesses_not_stale`
  and the generator-internals test were removed as no longer meaningful.
- Shared hooks still resolve their OWN namespace's bb.py via
  `Path(__file__).parents[1]` — that part is unchanged.
