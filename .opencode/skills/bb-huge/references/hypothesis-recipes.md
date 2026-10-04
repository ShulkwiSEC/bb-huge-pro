# Hypothesis Recipes — prompt patterns integrated into bb-huge

These are reasoning recipes, not independent workflows. Use one recipe inside the normal bb-huge
hunt loop when the current artifacts are too broad, a branch is stalled, or a specialist needs a
clear task. Feed only in-scope artifacts and preserve evidence refs instead of dumping full logs.

## Recipe A — attack-surface compression

**Use when:** recon/browser/source artifacts are large and the next security question is unclear.

Produce exactly:
1. actors/roles;
2. sensitive objects or state;
3. trust boundaries;
4. state-changing workflows;
5. parsers/fetchers/uploads/callbacks/query-like sinks;
6. up to five security invariants worth testing;
7. the single highest-information next experiment and why.

The output becomes target-model context. It does not create findings.

## Recipe B — falsifiable hypothesis builder

**Use when:** a suspicious behavior exists but the claim is vague.

Convert the behavior into:

```yaml
claim: <attacker capability -> broken boundary -> impact>
control: <baseline>
variant: <one changed variable>
expected_secure: <secure behavior>
discriminator: <what would distinguish vulnerable vs benign>
minimum_evidence: <artifact refs needed>
```

If the claim cannot be written this way, keep it as an observation.

## Recipe C — authorization differential

**Use when:** two controlled identities/roles interact with the same object or action.

Build a small matrix across:
- actor identity/role;
- object ownership/tenant;
- read vs. state-changing action;
- expected policy result;
- actual result/evidence ref.

Highlight only rows where the actual result violates the expected invariant. Do not infer a
cross-user issue from a single identity.

## Recipe D — state-machine / business-logic review

**Use when:** checkout, invite, approval, quota, redemption, subscription, recovery, onboarding,
or multi-step workflows exist.

Model legal states and transitions first. Then identify:
- transition whose prerequisite may be client-controlled;
- transition that might be replayed/reordered;
- server-side value that might be trusted from stale/client state;
- invariant spanning two requests rather than one.

Choose one safe transition experiment against controlled state. Avoid real financial loss or other
users' data.

## Recipe E — API/schema delta

**Use when:** OpenAPI/GraphQL/mobile-client artifacts reveal multiple versions or hidden fields.

Compare versions/roles for:
- objects/functions exposed to a weaker role;
- write operations missing from the visible UI;
- fields returned beyond the workflow's need;
- authorization differences between sibling endpoints/mutations;
- legacy routes whose invariant differs from the current route.

Return hypotheses, not a generic OWASP checklist.

## Recipe F — source-to-sink code review

**Use when:** source code is available.

For one candidate path, trace:
`attacker-controlled source -> validation/normalization -> authorization/trust decision -> sensitive sink/state`.

Return file:line evidence for each hop, the expected invariant, and the smallest safe runtime/unit
experiment that would confirm exploitability. Static suspicion remains a hypothesis until the
execution path is feasible in the authorized context.

## Recipe G — result disambiguation

**Use when:** a response/timing/error difference looks promising but could be benign.

List the two or three plausible explanations. For each, state one observation that would be unique
to that explanation. Choose the cheapest safe test that maximally separates them. Run only that
test next.

## Recipe H — negative-result pivot

**Use when:** a concrete hypothesis was falsified.

Return:
1. exactly what was falsified;
2. what remains untested;
3. whether the target model changed;
4. one adjacent hypothesis with a different mechanism, or a recommendation to switch surface.

Never respond by expanding the payload list against the same failed mechanism.

## Recipe I — evidence sufficiency review

**Use when:** a branch feels “confirmed” but promotion/reporting is uncertain.

Check evidence against:
- scope/policy;
- reproducibility;
- violated invariant;
- attacker prerequisites;
- causal link;
- controlled impact;
- duplicate status;
- platform PoC expectations.

Output `promote`, `stay hypothesis`, or `close`, plus the single missing proof when not promotable.
This is a quality gate, not a severity ranking.

## Recipe J — specialist dispatch packet

**Use when:** handing one hypothesis to another agent.

Send only:

```yaml
program: <id/name>
scope_verdict: <in-scope + key rule>
target: <exact workflow/asset>
identity: <session label/role; no raw secret>
hypothesis: <one falsifiable claim>
control_ref: <ref|none>
variant_ref: <ref|none>
expected_secure: <expected behavior>
next_experiment: <one bounded test>
stop_condition: <what ends this branch>
return: <evidence refs + verdict + next recommendation>
```

This keeps “community prompts” and specialist personas subordinate to bb-huge's shared evidence and
scope model instead of spawning disconnected workflows.
