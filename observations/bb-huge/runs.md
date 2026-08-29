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
