# Lead orchestrator memory

- The portal and per-program continuity files are lifecycle truth; chat is not.
- Route through `.claude/coordinators.json` and `.claude/rules/orchestration.md`.
- Formatting-rule changes require re-dispatching affected stored reports.
- [Program workspace init](program_workspace_init.md) — workspace lives at `programs/<slug>/` (portal auto-creates it), never `programs/workspaces/<slug>/`; use `bb-init-workspace.py` for the hand-written files.
