## 2026-08-28 — program memory and Graphify continuity

- **Task:** Diagnose why program agents were not growing shared memory or using Graphify.
- **Outcome:** partial
- **What worked:** The root graph was healthy; `graphify query "program memory workflow"` returned both code and `memory/` notes.
- **What failed:** Program workspaces exposed `.claude` and `.mcp.json` but not `memory/` or `graphify-out/`. Session start/end SOPs described portal continuity without requiring Graphify query, durable-note triage, rebuild, or retrieval verification. Existing agents also only recently gained `memory: project`, so older runs could not grow their agent-memory files.
- **Improvement:** Symlink shared memory and graph output in the workspace initializer; make query and memory/rebuild checkpoints explicit and observable in program progress.
- **Errors:** none

---
date: 2026-08-29
skill: bb-huge
task: Amendment applied via amend-skill
outcome: amendment
what_worked: |
  Added an always-on tool-first rule and graph-indexed tool playbooks, seeded
  with a locally validated WPScan workflow while preserving manual verification.
what_failed: |
  Existing guidance named individual tools but did not require technology-aware
  selection or retain reusable usage knowledge after a run, encouraging agents
  to recreate mature scanner behavior manually.
errors: |
  N/A
notes: |
  Amendment type: add-condition
  Rationale: Route repetitive coverage through installed specialist programs and
  grow sanitized operational memory without treating scanner output as proof.
---

---
date: 2026-09-12
skill: bb-huge
task: Amendment applied via amend-skill
outcome: amendment
what_worked: |
  Added a provider-neutral mission persistence contract to bb-huge, the
  interactive resume checklist, and lead orchestration; added tri-harness test
  coverage and regenerated Codex/OpenCode from the Claude canonical source.
what_failed: |
  More than 15 hunts ended without the requested result or operator approval.
  The resume checklist treated an empty queue, missing authenticated session, or
  operator-only decision as permission to stop the entire mission.
errors: |
  N/A
notes: |
  Amendment type: add-condition
  Rationale: A blocker must pause one branch, not terminate an explicitly
  persistent hunt; completion or stopping still requires evidence or operator
  approval while scope and safety remain mandatory.
---

---
date: 2026-09-12
skill: bb-huge
task: Amendment applied via amend-skill
outcome: amendment
what_worked: |
  Added a mandatory tri-provider harness feedback loop backed by one durable,
  deduplicated report/goal and an operator ship notification.
what_failed: |
  Reproducible harness problems, recurring friction, and feature proposals could
  remain only in chat or isolated provider memory, causing repeated failures and
  lost upgrade opportunities.
errors: |
  N/A
notes: |
  Amendment type: add-condition
  Rationale: Make harness self-improvement observable, persistent, deduplicated,
  and actionable across Claude, Codex, and OpenCode.
---
