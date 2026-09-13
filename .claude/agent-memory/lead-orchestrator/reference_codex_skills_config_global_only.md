---
name: reference_codex_skills_config_global_only
description: "Codex honors skills.config only from the global config layer, not project .codex/config.toml — a per-project skill-disable block is a no-op"
metadata: 
  node_type: memory
  type: reference
  originSessionId: b6e67c59-300a-48b0-88f8-8be274dd0833
  modified: 2026-09-13T21:14:35.219Z
---

Codex (codex-cli 0.154.0) reads `skills.config` (`[[skills.config]]` `enabled=false`) **only from the global/`-c` config layer, never from a project `.codex/config.toml`**. Verified 3 ways in 2026-09-13:

- `codex debug prompt-input -c 'skills.config=[{path=".../SKILL.md",enabled=false}]'` → skill removed from the catalog.
- The identical entries written into project `.codex/config.toml` → **no effect** (still 330 skills, `catalog_warning=yes`), including under real `codex exec`.
- Disable `path` must point at `.../<skill>/SKILL.md` (not the dir) AND match the discovered root path exactly.

Consequence: `scripts/sync_codex_harness.py` used to emit a 294-entry disable block into `.codex/config.toml` — pure dead config. Removed it 2026-09-13; the full skill catalog stays discoverable. Skill roots seen: r0=`.codex/skills` (245), r5=`.agents/skills` (75, disjoint from r0), r3=host `.system` (5).

CORRECTION 2026-09-14 (was wrong before): the "Exceeded skills context budget" warning is NOT benign. Official docs (learn.chatgpt.com/docs/build-skills): the initial skills list is capped at **2% of the model context window, or 8000 chars when the window is unknown**; over budget Codex strips ALL descriptions, then omits skills. Fresh `codex exec` proof: it drops descriptions for every skill AND omits ~28 skills on the default `gpt-5.6-sol` / ~19 on `gpt-5`(-codex). So implicit browse-discovery IS degraded — this is a catalog-SIZE problem, not a config toggle. Mitigant that survives: **progressive disclosure** — "when Codex selects a skill it loads the complete SKILL.md regardless of budget," so a skill invoked by explicit name (as our specialist agents do) still works even if omitted from the list.

FIXED 2026-09-14 by option (a) — curated materialization. `sync_codex_harness.py` now writes only `_KEEP_BASE ∪ _referenced_skills()` (~60) into `.codex/skills` instead of all ~350; `_kept_skills()` guards that every agent/rule-named skill stays in the set, and `test_harness_parity` enforces `referenced ⊆ codex_skills` and `len(codex_skills) < len(claude_skills)`. Result: real `codex exec` budget message downgraded from hard omission ("All descriptions removed + 28 skills not included") to soft ("descriptions shortened, Codex can still see every skill"). Note `.claude/skills` is NOT a Codex root, so trimmed skills are unavailable to Codex (full library still serves Claude/OpenCode). Option (b) — global `~/.codex/config.toml` skills.config — works but is non-portable; not used. Residual pressure from the `.agents/skills` (r5, 75) root remains if a zero-warning fully-described list is ever wanted.
