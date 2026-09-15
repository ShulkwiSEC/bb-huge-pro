---
name: feedback_lifecycle_hook_owned
description: Lifecycle state persistence is hook-owned; the hunting model must NOT hand-write cursors/continuity
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 95334230-ec19-4060-9782-cc4a27733a7a
  modified: 2026-09-15T20:22:32.817Z
---

Operator (2026-09-15) was frustrated that the hunting model (primary model: **luna**)
spent ~90% of its budget on lifecycle bookkeeping — hand-writing `.bb-hunt-progress`,
the `.jsonl` ledger, and `bb-continuity add/commit` after every action — and only ~10%
on real hunting. Fixed in commit 8e991b1.

**Why:** the mechanical persistence already runs in hooks
(`provider_checkpoint_hook.py` on Stop/PreCompact + `app/continuity.py`), and the
portal is the source of truth (PostToolUse `provider_workspace_sync.py` mirrors it).
The manual mandate in the rules was pure duplication / token waste.

**How to apply:** hooks own lifecycle state. The model's only cursor duty is to read
`.bb-continuity/HEAD` (`./bb-continuity status`) to resume and leave ONE next-action
line in `.bb-hunt-progress`; never re-derive the multi-field cursor or run
bb-continuity add/commit each cycle. Rewrote memory.md §Persistent execution cursor,
orchestration.md (step 5 + mission loop + end-of-turn), CLAUDE.md durable loop, and
the codex Stop-hook continuation prompt (no longer demands writing/committing state).
Synced to .codex/.opencode. Applies to all 3 providers. [[tool_bb_gym]]

**Routing lesson:** `codex:codex-rescue` here spawned a DETACHED codex task that ran
25 min with `--dangerously-bypass-approvals-and-sandbox` and produced ZERO file
changes; had to kill it and implement directly. Verify a codex-rescue task is
actually producing edits (watch `git status`) before waiting on it; don't assume it
works. Also: bypassed headless runs leak (a codex run moved READ.md into gym/ and
dumped a session file to repo root — now gitignored).
