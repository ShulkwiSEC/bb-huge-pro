---
name: feedback_semantic_checkpoints
description: Hooks enforce deterministic boundaries; sessions checkpoint exact state at semantic milestones
metadata:
  node_type: memory
  type: feedback
  modified: 2026-09-16
---

Two failed extremes were observed:

- Per-action manual bookkeeping consumed most hunting context.
- Hook-owned Stop continuation replayed one stale branch 21 times because the hook
  inferred live mission state from a legacy compatibility file.

Current contract: native Goal mode owns continuation. The provider reads
`.bb-continuity/HEAD` on resume and runs `bb-continuity add`/`commit` only at a
meaningful state transition or before compaction, handoff, or yield. Portal records
hold granular evidence and claims; Flask refreshes filesystem mirrors after API
mutations. Hooks only enforce deterministic structured-write boundaries.

See
`memory/inbox/harness-feedback/2026-09-16-stop-hook-stale-continuation-loop.md`.
