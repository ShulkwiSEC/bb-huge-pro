# bb-recon — hypothesis-producing reconnaissance

Recon exists to answer security questions and create testable hypotheses. It is not a contest to
maximize host, URL, or scanner-hit counts.

## Preflight

Before active recon:
- read `bb_get_program_brief(program_id)` and current scope/policy;
- check `bb_get_recon_summary(program_id)` and prior dead ends;
- confirm the intended asset/host is in scope;
- note rate/automation restrictions and the current authorization window.

Passive/offline analysis may continue when an active branch is waiting on scope clarification.

## Preferred execution path

If the bb-huge deterministic recon engine exists, use its resumable pipeline instead of rebuilding
ad-hoc command chains:

```text
bb recon start   <program/target>
bb recon status  <program/target>
bb recon resume  <program/target>
bb recon sync    <program/target>
```

Use the matching MCP/runtime commands when available. If the pipeline is unavailable, collect the
same evidence with allowed local tools; tool absence must not change the reasoning loop.

## Thin-slice stages

### 1. Known surface + passive sources

Establish only what is needed to prioritize:
- canonical in-scope hosts/assets;
- historical/client-discovered URLs that map to real workflows;
- public technology/framework clues;
- obvious API/mobile-client relationships;
- prior program findings/dead ends relevant to the same workflow.

Persist results in batches where possible. Do not paste raw secrets or large recon dumps into the
agent context.

### 2. Liveness and workflow discovery

For allowed active recon, identify which already-in-scope hosts actually expose an application and
what meaningful workflows they contain. Prefer:
- login/recovery/invite/SSO flows;
- object-bearing API routes;
- state-changing actions;
- uploads/imports/parsers;
- server-side fetch/callback features;
- administrative or privileged workflows whose access policy is testable;
- proxy/cache/routing boundaries.

A live, fingerprinted workflow is higher-value than an unresolved hostname with no behavior.

### 3. Authentication/role model

When auth exists, map:
- anonymous vs authenticated reachability;
- role/tenant distinctions visible to controlled identities;
- session/token lifecycle;
- ownership-bearing identifiers;
- state-changing actions each role should or should not perform.

Do not claim cross-user impact without controlled identities and evidence.

### 4. Client/source artifact mining

Use JS/mobile/source artifacts to answer concrete questions:
- what endpoints or mutations exist that the visible UI hides?
- which parameters/fields influence authorization or sensitive state?
- are there sibling/legacy versions with the same intended invariant?
- are there parsers, fetchers, callbacks, or other trust-boundary transitions?

Artifacts create hypotheses; they do not by themselves prove a vulnerability.

## Recon → hypothesis handoff

Stop breadth recon when one surface supports a meaningful hypothesis. Convert the signal using
`hypothesis-recipes.md` Recipe A/B and enter the normal hunt loop.

A recon lead should hand off:

```yaml
target: <exact in-scope workflow/asset>
identity: <role/session label if relevant>
signal: <what artifact/behavior was observed>
security_invariant: <what should hold>
hypothesis: <falsifiable claim>
next_experiment: <one safe discriminating test>
evidence_refs: <recon refs>
```

## Prioritization

Prefer surfaces with:
- real application behavior and meaningful trust boundaries;
- direct attacker control/reachability;
- state change or sensitive data/privilege implications;
- a differential signal that can be tested cheaply;
- low duplicate risk based on portal memory.

Penalize:
- unresolved inventory;
- branches requiring destructive/high-intensity proof;
- routes already falsified by prior evidence;
- generic “interesting technology” with no plausible security invariant.

## 403 / 429 / blocking behavior

A blocked response is a branch state, not permission to increase intensity. Record it, verify with a
small allowed manual control if useful, and either lower intensity, wait for an allowed retry, or
pivot. Do not push through program/WAF/rate controls simply to make recon complete.

## Persistence

Use batch imports for real tool output when supported. Use targeted endpoint/recon searches instead
of listing entire tables into context. Store references to artifacts, not copies of large outputs.

## Recon stop conditions

Stop or pivot when:
- a meaningful hypothesis exists → test it now;
- two recon expansions produce no new hypothesis → stop breadth expansion;
- current surface yields only low-value/no-boundary inventory → choose another in-scope surface;
- active execution would violate scope, policy, or rate constraints → park branch;
- the next useful question can be answered from existing portal/artifact data → query rather than
  re-run tools.
