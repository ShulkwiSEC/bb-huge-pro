---
name: tool-init-workspace-no-agents-md
description: bb-init-workspace.py now emits AGENTS.md for codex/opencode (fixed 2026-09-12); no longer hand-write it
metadata:
  type: reference
---

`AGENTS.md` is the context file BOTH the Codex and OpenCode harnesses read; the
portal only generates the Claude-facing `CLAUDE.md`. Originally
`bb-init-workspace.py` did not emit AGENTS.md, so fresh workspaces served only
Claude (only the reference `programs/nournet/` had a hand-written one).

**Fixed 2026-09-12:** added `render_agents_md()` + an `"AGENTS.md"` entry to the
`FILES` dict in `.claude/skills/bb-huge/scripts/bb-init-workspace.py` (derives
scope/notes from the portal record, includes tri-harness identity: codex->
`codex`, opencode->`opencode`). Synced to `.codex`/`.opencode` via
`scripts/sync_codex_harness.py` + `sync_opencode_harness.py`; `--selftest` and
`tests/test_harness_parity.py` cover it.

**How to apply:** Just run the initializer — AGENTS.md is generated with the
other hand files. To regenerate only AGENTS.md on an existing workspace without
clobbering reconciled scope files, `rm AGENTS.md` then re-run WITHOUT `--force`
(missing files are created, existing ones skipped). See [[program_workspace_init]].
