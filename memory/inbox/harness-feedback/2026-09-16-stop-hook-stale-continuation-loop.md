---
title: Stop hook replays stale hunting branches
status: superseded
provider: codex
reported: 2026-09-16
inbox_id: none
---

# Stop hook replays stale hunting branches

## Goal
Keep hooks deterministic and non-orchestrating so a provider can close or rotate a
branch without a stale hook reopening it.

## Impact
One saved Codex hunt contains 21 identical hook continuations after the referenced
branch had produced negative evidence. The loop consumed turns, encouraged duplicate
tests, and displaced broader hunting work.

## Reproduction and evidence
1. Start Codex with a non-terminal legacy `.bb-hunt-progress` next action.
2. Finish or reject that branch without rewriting the compatibility file.
3. End a turn. `provider_checkpoint_hook.py` returns `decision: block` with the stale
   next action.
4. The hook reparses the legacy file on every Stop, dropping
   `stop_continuation_count`; the nominal three-attempt limit resets forever.
5. Evidence: `codex-session-01a0a99f-9213-7ed0-9f55-7995a99e7cc9.md` contains 21
   byte-identical `hook prompt:` entries.

## Proposed change
Remove lifecycle and post-tool hooks. Use provider-native Goal mode for continuation,
simple `PROGRESS.md` state for recovery, and Flask's existing after-request workspace
refresh. Retain only the deterministic structured-write guard. The former CAS proposal was
superseded by the compact context architecture.

## Acceptance checks
- [ ] Codex config has no Stop, PreCompact, or PostToolUse hook.
- [ ] Claude settings and OpenCode plugin have no lifecycle or workspace-sync hook.
- [ ] Generated provider paths, `.env*`, and `secrets.md` remain blocked.
- [ ] Portal API mutation tests still prove workspace mirrors refresh.
- [ ] Claude, Codex, and OpenCode parity checks pass.

## Progress
- 2026-09-16: Root cause reproduced from the saved session. Implementation started.
- 2026-10-04: Superseded by removing the hook-fed checkpoint system and migrating workspaces to `PROGRESS.md`; the stale-branch replay path no longer exists.
