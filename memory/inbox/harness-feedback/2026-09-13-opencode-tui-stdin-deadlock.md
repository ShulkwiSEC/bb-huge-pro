---
title: OpenCode TUI freezes after first message
status: shipped
provider: opencode
reported: 2026-09-13
inbox_id: none
---

# OpenCode TUI freezes after first message

## Goal
Keep OpenCode lifecycle and post-tool hooks from reading the interactive TUI stdin.

## Impact
The first `session.idle` event deadlocks the plugin and prevents typing or scrolling.

## Reproduction and evidence
1. Start OpenCode in a bb-huge workspace and submit one message.
2. The `session.idle` plugin awaits `provider_checkpoint_hook.py`, which calls `json.load(sys.stdin)` without receiving a payload.
3. The child inherits the TUI's open stdin and never reaches EOF, so the awaited event handler never returns.

## Proposed change
OpenCode hooks use event arguments or workspace context and never read stdin; opencode and opencode retain their JSON stdin contract.

## Acceptance checks
- [x] Regression processes exit while their inherited stdin pipes remain open.
- [x] Hook/continuity tests pass.
- [x] Generated opencode and OpenCode harnesses pass parity checks.
- [x] Installed OpenCode discovers the fixed plugin and completes a first message.

## Progress
- 2026-09-13: Root cause reproduced in both OpenCode Python hook adapters; fix and regression in progress.
- 2026-09-13: Shipped. Both held-stdin regressions pass, sync checks pass, `opencode debug config` returns valid JSON, and a real `opencode run` completed with `OK` and exit 0.
