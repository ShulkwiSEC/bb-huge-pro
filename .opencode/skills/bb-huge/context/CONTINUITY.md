# Continuity module
Load on resume, compaction, handoff, yield, or concurrent work.

## Versioned continuity
Run `./bb-continuity status` before acting after a resume/handoff. Treat its checkpoint as the concurrency-protected execution cursor and portal records as operational truth.

Before compaction/handoff/yield, stage complete compact state with:

```bash
./bb-continuity add --state <state.json>
./bb-continuity commit --actor <provider> --message <reason>
```

A HEAD conflict means reload and merge, never overwrite.

The workspace `.git/` versions durable artifacts; Git commits still require explicit operator authorization and are separate from continuity commits.

`.bb-hunt-progress*` is a human-readable compatibility view, not a second source of truth. Update it only after meaningful attempts, and append concise evidence events without secrets/raw dumps.

## Resume contract
Resume from the checkpoint's exact `next_action`. Do not restart broad recon, reread all memory, or reconstruct the session from chat unless the checkpoint is missing/corrupt.

## Handoff packet
A handoff should contain only:
- provider/session owner;
- target/workflow and identity/role;
- hypothesis ID/claim;
- scope constraints;
- evidence refs for control/variant;
- last decision;
- exact next test;
- blocker, if any.

No broad credentials, raw histories, or pasted logs.
