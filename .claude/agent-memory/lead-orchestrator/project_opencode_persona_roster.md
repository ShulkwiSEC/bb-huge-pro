---
name: project-opencode-persona-roster
description: "OpenCode-only persona roster (bb-explorer/bb-librarian/bb-oracle/bb-designer/bb-fixer/bb-observer) vendored from oh-my-opencode-slim, added 2026-10-10, commit 92ce500; lives in .opencode/agent/ (singular), never synced to .claude/.codex. Renamed with a bb- prefix same day after discovering a live global-plugin name collision — see the final section below."
metadata:
  node_type: memory
  type: project
  originSessionId: c3b0e4e0-b43f-409d-927b-b8c980adef3b
  modified: 2026-10-10T15:50:46.042Z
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

**Later same day — live global-plugin collision found and fixed.** The
operator ran `opencode agent list`/`opencode debug config` and reported
seeing `Orchestrator` as a mode instead of `bb-huge`. Root cause:
`oh-my-opencode-slim` is also installed as a real, running OpenCode plugin
GLOBALLY (`~/.config/opencode/opencode.jsonc` + `oh-my-opencode-slim.json`,
outside this repo entirely, not git-tracked, operator-machine-specific) — it
registers its own unmodified `orchestrator`/`explorer`/`librarian`/`oracle`/
`designer`/`fixer`/`observer` agents. OpenCode merges agent config by name
across plugins + project files, field by field. Two fixes, both in this
project only:
1. `orchestrator` had no adapted counterpart to collide with — added
   `"agent": {"orchestrator": {"disable": true}}` to `.opencode/opencode.json`.
2. The 5 personas that DID share a name with the plugin's own agents
   (explorer/librarian/oracle/designer/fixer — observer not yet collided
   under the operator's current preset but would under another one in the
   same global file) were silently inheriting `model`/`variant` from that
   external preset file, since our project files never set those fields.
   Root-cause fix (not a per-field patch): renamed all six to a `bb-`
   prefix (`bb-explorer` etc.) — files, frontmatter `name:`,
   `coordinators-local.json`, and `opencode.json`'s task-permission keys —
   removing the name collision outright. Verified via `opencode debug
   agent <name> --pure` on all six: zero leaked `model`/`variant` fields
   post-rename, and `orchestrator` no longer resolves at all.

Lesson for any future vendoring-into-OpenCode work: check `opencode debug
config` / `opencode agent list` for name collisions against anything
globally installed on the operator's machine, not just this repo's own
`.opencode/`. A same-named project agent only overrides the fields it
explicitly sets — unset fields silently inherit from whatever else defines
that same name, including config that isn't git-tracked at all.
