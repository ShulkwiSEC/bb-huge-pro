---
name: project-workspace-sync-cli
description: DB-authoritative workspace mirror + bb CLI 1.1.0 — how agents read program records as files
metadata: 
  node_type: memory
  type: project
  originSessionId: 7be9b693-a83d-42c8-afe2-89c8030ea9ea
  modified: 2026-09-13T11:24:24.298Z
---

Codex + this session (2026-09-13) shipped a DB→FS mirror so agents can `cat`/`rg`
program records instead of MCP/DB round-trips (the [[feedback-agent-file-interface]]
idea). Three triggers, one generator (`app/workspaces.py:sync_program_workspace`):

- MCP tool `bb_sync_workspace(program_id)`
- CLI `bb workspace sync --program <id> [--json]`
- REST `POST /api/v1/programs/<id>/workspace/sync`

Writes under `programs/<slug>/`: `observations/observation-<id>.generated.md`,
`hypotheses/`, `findings/` (YAML frontmatter + "will be overwritten" banner) and
`surface/{assets,endpoints,coverage,context}.json`. Idempotent; stale
`*.generated.md` are deleted. One-way DB→FS only — files are read mirrors, DB is
truth. `bb` is a `~/.local/bin/bb` symlink (+ zsh alias) to the canonical
`.claude/skills/bb-huge/scripts/bb.py` (v1.1.0: --json/--fields/--dry-run,
semantic exit codes 2/3/4/5/75). Feature is implemented, live-verified, and
tested but **not yet git-committed** (awaiting operator authorization).
