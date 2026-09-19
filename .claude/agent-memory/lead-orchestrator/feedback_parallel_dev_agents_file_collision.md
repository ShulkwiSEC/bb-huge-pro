---
name: feedback_parallel_dev_agents_file_collision
description: Two concurrent dev-lifecycle-architect dispatches on disjoint .py files still collided on shared docs/changelog/MEMORY.md files
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 21a9bd35-466e-48fb-9acf-90d6db45b53e
  modified: 2026-09-19T08:22:12.638Z
---

Dispatched two `dev-lifecycle-architect` runs concurrently against the same working tree (no
`bb-continuity swarm` worktree isolation) for two related but separately-scoped recon-engine bugs.
Gave each an explicit disjoint file list for the `.py` changes, which worked — no code collided.
But both agents also touch `CHANGELOG.md`, `documentations/system/20-recon-engine.md`, and
`MEMORY.md` at session end (per this repo's own conventions), and one agent's `git add`/commit
swept up the other's already-edited-but-uncommitted doc/memory changes into its own commit. Content
was correct either way — nothing lost — but commit attribution ended up co-mingled and each agent
had to explain the discrepancy in its own report.

**Why:** two agents writing to the same non-worktree-isolated checkout race on any file outside
their assigned code scope, even when the code scope itself is genuinely disjoint. Shared
"end-of-task" files (CHANGELOG, docs index, MEMORY.md) aren't naturally partitioned per task.

**How to apply:** when dispatching 2+ system-build (`dev-lifecycle-architect`/`deployment-architect`/
`ux-*`) agents concurrently against the same repo, either (a) serialize them if the task is small
enough that the wait is cheap, or (b) set up `bb-continuity swarm` worktrees per
[[team-mode.md]] even though that rule is written for hunting workers — the same isolation
argument applies to concurrent portal-dev agents. If running them un-isolated anyway (as done
here, accepted the risk for speed), call it out explicitly in the dispatch prompt so each agent
expects and reports on the collision rather than being surprised by it.

**2026-09-19 recurrence — a second, sharper mechanism:** dispatched `dev-lifecycle-architect`
(backend: `app/cve_lookup.py`, `api.py`, `mcp_server.py`, tests) and `ux-web-architect` (frontend:
`_category_table.html`, `data-table.js`, `detail.html`) concurrently with disjoint file scopes
stated explicitly in both prompts. Backend agent ran `git stash`/`git stash pop` mid-session
(likely to get a clean tree for a test run) — this transiently reverted the frontend agent's
*uncommitted* edits on the shared working tree. It self-healed (stash pop restored them) and both
final commits ended up clean and disjoint, but it was luck of timing, not the isolation actually
holding. `git stash` acts on the whole working tree regardless of which files an agent believes it
"owns." Add to the dispatch prompt: system-build agents must not run `git stash`/`git checkout --`/
`git reset` (even scoped) on a shared un-isolated tree while a sibling agent may have concurrent
uncommitted work — use `git stash push -- <specific paths>` or just commit-then-continue instead.
