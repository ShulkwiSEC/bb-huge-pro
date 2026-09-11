---
name: feedback-commit-on-main
description: Commit directly on main in bb-huge — every session, no feature branches
metadata:
  type: feedback
---

The operator directed (2026-09-11, reaffirmed) to commit directly on `main` for bb-huge — in EVERY session, including other/parallel Claude Code sessions. Do not create feature branches for this repo by default.

**Why:** solo operator on bb-huge; branch-per-change adds merge friction they don't want.

**How to apply:** commit straight to `main`. This overrides the generic "branch first when on the default branch" harness default. Still stage only the task's own files — never sweep in unrelated working-tree edits from another in-flight session (e.g. harness rules, SKILL.md, api.py, topbar.html). Delete stale merged branches rather than leaving them. Revisit only if the operator says otherwise.
