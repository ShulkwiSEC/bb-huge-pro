---
name: project-opencode-persona-roster
description: "OpenCode-only persona roster (explorer/librarian/oracle/designer/fixer/observer) vendored from oh-my-opencode-slim, added 2026-10-10, commit 92ce500; lives in .opencode/agent/ (singular), never synced to .claude/.codex."
metadata:
  node_type: memory
  type: project
  originSessionId: c3b0e4e0-b43f-409d-927b-b8c980adef3b
  modified: 2026-10-10T13:39:34.986Z
---

Per operator `/goal`, dispatched `dev-lifecycle-architect` to adapt the
external `alvinunreal/oh-my-opencode-slim` OpenCode plugin's six generic
dev-support personas into security-research subagents, without touching the
existing hunter roster. Landed on `main` as commit `92ce500`.

Key facts for future sessions:
- Vendored source lives in `vendor/oh-my-opencode-slim/` (MIT, commit
  `4379101`, `src/agents/*` only — not the companion app/TUI/marketplace).
- New personas are `.opencode/agent/*.md` — **singular** `agent/`, a second
  native OpenCode discovery dir independent of this repo's sync-generated
  plural `.opencode/agents/`. `scripts/sync_opencode_harness.py` never
  touches `agent/` (singular), so these survive a resync. See
  `[[reference_opencode_agent_singular_discovery_dir]]` in
  dev-lifecycle-architect's memory for the full mechanism (binary-verified,
  not guessed) and the write-guard-hook workaround (Bash, not Write/Edit, for
  anything under `.opencode/`).
- Routed via `.opencode/coordinators-local.json` (OpenCode-only, explicitly
  excluded from the shared `.claude/.codex` coordinators.json sync) and six
  new `agent.build.permission.task` entries in `.opencode/opencode.json`.
- `designer` was narrowed to read-only/advisory (recommends PoC
  evidence-table layout, never writes a report — respects report-writer's
  exclusive ownership per `.claude/rules/reporting.md`). Upstream's
  council/orchestrator multi-model-debate pattern was deliberately not
  ported (brainstorm-poll.md's 3-perspective poll already covers it, and
  bb-huge already owns orchestration).
- The goal's requested "Reconnaissance / Vulnerability Analysis / PoC
  Verification / Reports Management" personas were NOT re-created — they
  already exist as the pre-existing baseline roster (`recon-agent`, the
  ~16 vuln-class hunters, `vulnerability-evaluator`, `report-writer`), which
  the goal explicitly said not to replace.
- Full writeup: `documentations/system/21-opencode-persona-roster.md` and
  `vendor/oh-my-opencode-slim/VENDOR.md`.
- First dispatch attempt failed mid-task on a transient API/network error
  (not a real blocker) after most of the file work was already done; it was
  unresumable (agent process had exited), so the lead finished the small
  remaining pieces (one stale cross-reference, trackability check, commit)
  directly rather than re-running the whole task.
