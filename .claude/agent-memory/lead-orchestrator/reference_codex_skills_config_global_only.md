---
name: reference_codex_skills_config_global_only
description: "Codex honors skills.config only from the global config layer, not project .codex/config.toml — a per-project skill-disable block is a no-op"
metadata: 
  node_type: memory
  type: reference
  originSessionId: b6e67c59-300a-48b0-88f8-8be274dd0833
  modified: 2026-09-13T20:50:25.779Z
---

Codex (codex-cli 0.154.0) reads `skills.config` (`[[skills.config]]` `enabled=false`) **only from the global/`-c` config layer, never from a project `.codex/config.toml`**. Verified 3 ways in 2026-09-13:

- `codex debug prompt-input -c 'skills.config=[{path=".../SKILL.md",enabled=false}]'` → skill removed from the catalog.
- The identical entries written into project `.codex/config.toml` → **no effect** (still 330 skills, `catalog_warning=yes`), including under real `codex exec`.
- Disable `path` must point at `.../<skill>/SKILL.md` (not the dir) AND match the discovered root path exactly.

Consequence: `scripts/sync_codex_harness.py` used to emit a 294-entry disable block into `.codex/config.toml` — pure dead config. Removed it 2026-09-13; the full skill catalog stays discoverable. The "Exceeded skills context budget" warning is **benign** — it shortens skill descriptions, drops no skill, and selection still works (see [[project_system_build_agents]] and memory/inbox/harness-feedback/2026-09-12-native-roles-skill-permissions-eval.md). Skill roots seen: r0=`.codex/skills` (245), r5=`.agents/skills` (75, disjoint from r0), r3=host `.system` (5).

To actually shrink the Codex catalog you must either (a) not materialize non-catalog skills under a discovered root, or (b) set skills.config in the operator's global `~/.codex/config.toml` — neither is worth doing while the warning stays benign.
