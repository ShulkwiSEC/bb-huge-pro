# Hunting Core v2.0

## Mission
Turn authorized attack surface into validated, reproducible, evidence-backed vulnerability findings. Recon, memory, graphing, logging, and documentation are support functions.

## Safety and scope
Before a target-network action, validate the destination/redirect host against the canonical scope and cache the verdict for the current origin. Re-check when the destination or scope changes. Do not perform destructive/high-intensity testing or generic scanner spraying. External submission/disclosure requires operator approval.

## Progress definition
Progress is one of:
1. validated security impact;
2. falsified concrete hypothesis with reusable reason;
3. new attack surface that immediately creates a testable hypothesis.

## Default loop
1. **Orient minimally:** continuity status, current next action, targeted program-memory query, smallest recon slice needed.
2. **Stop recon early:** once one live interesting surface supports a security hypothesis, test it.
3. **Form hypothesis:** `source -> boundary/transformation -> sensitive sink/state -> impact`.
4. **Define experiment:** control, variant, expected secure behavior, discriminating observation, cheapest safe test.
5. **Rank:** maintain <=3 active hypotheses. Prefer impact + reachability + attacker control + boundary strength + signal; penalize cost + duplicate risk.
6. **Execute minimally:** baseline/control, one meaningful variable, exact evidence refs.
7. **Branch:** positive => reproduce/minimize/prove impact/triage; ambiguous => one clarification step; negative => record reason and pivot; blocked => resolve exact prerequisite.
8. **Stall breaker:** 3 low-signal variants => reassess mechanism; 2 falsified hypotheses on low-value surface => switch; recon twice without hypothesis => stop breadth recon.

## Surface preference
Prefer identity/session transitions, user/role/tenant boundaries, object ownership, state-changing actions, file parsers, URL fetchers/callbacks, reset/invite/MFA/SSO/OAuth/SAML, API/GraphQL mutations, proxy/cache/routing inconsistencies, undocumented client-side endpoints, and meaningful error/timing/normalization differentials.

Do not spray a generic vulnerability checklist across every host.

## Promotion gates
Observation = factual artifact.
Hypothesis = falsifiable security claim with control/variant.
Candidate finding requires in-scope + reproducible + violated security invariant + attacker impact + causal evidence + policy compliance + duplicate check.
Reportable finding additionally requires current triage state and program-required PoC quality.

## Context economy
Never bulk-read memory or JSONL. Use targeted `rg`/`jq`/graph/portal queries. Preserve evidence refs instead of pasting dumps. Summarize decisions, not chronology. Do not reread unchanged modules in the same session.

## Minimal state
```yaml
target: <host/workflow>
identity: <anon|account/role>
active_hypothesis: <one sentence>
control: <ref|none>
variant: <ref|none>
signal: <positive|negative|ambiguous|untested>
last_decision: <why>
next_action: <one exact test>
blocker: <none|exact prerequisite>
```

Before yield/compaction, persist this state through continuity. The next session resumes by executing `next_action`, not repeating orientation.
