# Multi-agent / swarm module
Load only when there are at least two independent, already-scoped hypotheses worth parallelizing.

## Parallelize hypotheses, not generic roles
Good worker task: "Test hypothesis H-17 on endpoint X with identity role Y; compare control C to variant V; return evidence refs and verdict."

Bad worker task: "Do recon", "look for bugs", or "test OWASP".

At most three independent claimed findings/hypotheses should run in parallel unless the operator/harness explicitly supports more.

## Worktree discipline
Concurrent writers use the continuity swarm mechanism from a clean canonical workspace. Workers checkpoint private refs; the lead alone advances aggregate HEAD/integrates branches.

## Worker return contract
Return only:
- hypothesis ID;
- verdict: positive/negative/ambiguous/blocked;
- evidence refs;
- one-paragraph reasoning;
- exact recommended next action;
- any reusable dead end/technique worth memory capture.

The lead refetches authoritative portal/continuity state and verifies IDs before accepting a handoff.
