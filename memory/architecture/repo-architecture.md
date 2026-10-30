---
type: architecture
status: current
tags: [bbhunt, architecture]
---

# Repo architecture

The `app/` portal stores structured operational facts, `mcp_server.py` exposes
portal operations to agents, and `.opencode/` supplies the shared harness,
agents, rules, and skills.

Each local `programs/<workspace_slug>/` directory holds a live hunt's policy,
compact `PROGRESS.md`, and private artifacts. The shared `memory/` tree holds
reusable knowledge. Both are visible in the repository-root Obsidian vault;
Graphify indexes safe, non-ignored repository content into `graphify-out/`.

See [[knowledge-capture]], [[hunt-lifecycle]], [[program-workspaces]], [[finding-report-export]],
and [[platform-mcp-wiring]] (which per-harness config file is generated vs hand-edited).
