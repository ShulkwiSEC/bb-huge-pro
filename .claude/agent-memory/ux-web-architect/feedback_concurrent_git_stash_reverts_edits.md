---
name: feedback-concurrent-git-stash-reverts-edits
description: a concurrent dev-lifecycle agent running git stash/pop on the shared working tree transiently reverted my just-written template edits mid-task (2026-09-19) — re-read the file rather than assuming your own edit failed.
metadata:
  type: feedback
---

Mid-task on the recon-data-table work, a `Read` immediately after an `Edit` reported the file had
"changed on disk" and showed the pre-edit content — my `_category_table.html`/`detail.html` edits had
vanished. `git status`/`git reflog` showed a concurrent agent (backend CVE-lookup work in
`app/routes/api.py`, `mcp_server.py`, `tests/test_api.py`, `app/cve_lookup.py`) had run `git stash`
then `git reset` on the same shared working tree at repo root, sweeping up my uncommitted changes into
a stash; a moment later a `git stash pop` (also theirs) restored everything, including mine.

**Why:** bb-huge's git working tree at `/data/Work/bb-huge` is shared across concurrently dispatched
specialist agents with no per-task worktree isolation for this kind of frontend/backend split task —
matches the lead-orchestrator's own recorded parallel-dev-agent collision risk, just observed here as
a `git stash` race rather than a file-content collision.

**How to apply:** If a file you just edited reads back as unedited, do not assume your `Edit` call
silently failed or re-attempt it blindly — check `git status --short` and `git reflog -5` first. A
stash/pop cycle is self-healing (your content comes back), so re-`Read` and re-verify before
re-editing; only re-apply the edit if it is genuinely gone. Avoid running any `git` command yourself
mid-task on shared files beyond read-only `status`/`diff`/`log`/`reflog` while another agent may be
concurrently active, and stage/commit only your own specific files at the end, never `git add -A`.
