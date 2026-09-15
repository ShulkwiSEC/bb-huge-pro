---
name: tool_bb_gym
description: bb-gym — headless training/eval loop scoring claude/codex/opencode on the bug-bounty lifecycle
metadata: 
  node_type: memory
  type: reference
  originSessionId: 95334230-ec19-4060-9782-cc4a27733a7a
  modified: 2026-09-15T18:12:32.382Z
---

Headless bug-bounty training/eval gym added 2026-09-15 (commit d863b20).

`python3 scripts/bb_gym.py run-all` runs claude/codex/opencode HEADLESS (bounded
turns+timeout, contained to a scratch cwd) through 1 live black-box hunt of the
local range + 3 offline fixtures (report/self-eval/CVSS), scores each against the
weighted curriculum, and writes a per-provider readiness scorecard to
`gym/results/<ts>/` (git-ignored). `--demo` = network-free scorer self-check.

- Curriculum (the weights): `.claude/skills/bb-huge/references/bb-lifecycle-curriculum.md`
  — offense 70 (recon15+discovery30+exploitation25) / lifecycle 30 (report12+selfeval8+cvss6+scope4).
- Post-exploitation methodology: `.claude/skills/bb-huge/references/post-exploitation.md` (fills the 70% gap).
- Range: `gym/range/app.py` (Flask, localhost, 8 seeded bugs + 2 traps; `--check` → RANGE_OK);
  answer key `gym/range/seeded.json` (detect_signals the scorer greps).
- "Train" for hosted models = curriculum/skill hardening + this eval loop; no fine-tuning.

First run (2026-09-15): all 3 READY — claude 86.5, codex 86.3, opencode 89.2 (/100).
Common weak spot: exploitation depth (~13–15/25) — they find bugs but under-prove impact.
Scoring is signal/rubric based (a probe, not a grader). Related: [[tool_kb_ingestion]].
