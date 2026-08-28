## 2026-08-28 — program memory and Graphify continuity

- **Task:** Diagnose why program agents were not growing shared memory or using Graphify.
- **Outcome:** partial
- **What worked:** The root graph was healthy; `graphify query "program memory workflow"` returned both code and `memory/` notes.
- **What failed:** Program workspaces exposed `.claude` and `.mcp.json` but not `memory/` or `graphify-out/`. Session start/end SOPs described portal continuity without requiring Graphify query, durable-note triage, rebuild, or retrieval verification. Existing agents also only recently gained `memory: project`, so older runs could not grow their agent-memory files.
- **Improvement:** Symlink shared memory and graph output in the workspace initializer; make query and memory/rebuild checkpoints explicit and observable in program progress.
- **Errors:** none
