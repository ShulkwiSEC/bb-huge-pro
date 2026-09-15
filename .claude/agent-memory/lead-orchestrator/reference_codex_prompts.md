---
name: reference_codex_prompts
description: "How Codex custom prompts work here — repo source in .codex/prompts, activated to ~/.codex/prompts"
metadata: 
  node_type: memory
  type: reference
  originSessionId: 95334230-ec19-4060-9782-cc4a27733a7a
  modified: 2026-09-15T20:49:07.027Z
---

Codex custom prompts (added 2026-09-15, commit 5d51096).

**Mechanism (researched, official docs learn.chatgpt.com/docs/custom-prompts):**
- Codex reads custom prompts ONLY from the GLOBAL `~/.codex/prompts/` — NOT from a
  project-level `.codex/prompts/` (project-root support is open request openai/codex#4734).
- Invoked as slash commands `/prompts:<name>`; Markdown + YAML frontmatter
  (`description`, `argument-hint`); placeholders `$1`–`$9`, `$ARGUMENTS`, named `$FILE`, `$$`.
- OpenAI marks custom prompts **deprecated**, recommends **skills** (repo-shareable,
  implicitly triggerable). Skills = durable home; prompts = fast to weaponize a workflow.

**Our setup:** repo keeps the committed source at `.codex/prompts/` (Codex-owned,
hand-authored, NOT generated — survives `scripts/sync_harness.py`).
`python3 scripts/install_codex_prompts.py` symlinks `*.md` there into
`~/.codex/prompts/` so Codex loads them live. Re-run after adding a prompt.

Prompts present: `self-improve.md` → `/prompts:self-improve` (bounded Codex
self-improvement cycle; also authors new prompts/skills to grow the arsenal; ledger
`self-improve.log.md`). Related: [[reference_harness_integrity]], [[tool_bb_gym]].
