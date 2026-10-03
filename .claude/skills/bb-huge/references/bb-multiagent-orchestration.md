# bb-huge multi-agent orchestration

Use when at least two independent, already-scoped hypotheses can be tested without shared mutable
state. Parallelism is optional; evidence quality is the goal.

## Preconditions

- program/scope/policy known;
- each branch has a falsifiable hypothesis and exact target/workflow;
- required controlled identity/session labels exist;
- existing work checked and each branch can be claimed by one owner.

## Dispatch packet

Use `hypothesis-recipes.md` Recipe J. Include only program, scope verdict, target, identity label,
hypothesis, control/variant refs, expected secure behavior, next experiment, stop condition, and
required return artifacts. Do not send raw credentials or unrelated secrets.

## Parallelism

Default ceiling: three independent workers. Do not parallelize:
- multiple variants of the same hypothesis;
- branches that mutate the same controlled object/state;
- work that depends on another branch's yet-unproven result.

## Return contract

Each worker returns:
- verdict: positive / negative / ambiguous / blocked;
- evidence refs;
- what was actually proven/falsified;
- one next recommendation;
- claim/work-item release state.

## Merge rule

Merge by proof, not consensus. Same root cause → one record enriched by both reproductions. Conflicts
→ use one disambiguation test or keep the stronger causal evidence while marking uncertainty.

## Failure handling

Worker/tool failure does not become a security verdict. Release the claim, persist the blocker, and
continue another independent branch when available.
