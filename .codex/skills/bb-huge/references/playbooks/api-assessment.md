# Playbook: api-assessment

**Goal:** convert API/GraphQL/mobile-client artifacts into a ranked set of authorization, data,
state, and input-boundary hypotheses instead of mechanically walking a generic checklist.

## Preconditions

- API surface is in scope;
- schema/client artifacts or observed traffic identify real operations;
- controlled sessions exist for role/ownership claims;
- existing work checked.

## Build the model

Extract:
- operations and state-changing mutations;
- object identifiers/ownership fields;
- role/tenant expectations;
- sensitive response fields;
- versioned/sibling endpoints;
- server-side fields the UI does not expose;
- batching/resource semantics if relevant.

Then apply `hypothesis-recipes.md` Recipe E (API/schema delta) and rank the resulting hypotheses.

## High-information comparisons

Prefer differential comparisons that answer a security question:
- same object/action under two controlled roles/owners;
- current vs. legacy/sibling operation with the same invariant;
- UI-visible vs. client-discovered write operation;
- schema-declared vs. server-accepted fields;
- response field set vs. workflow need;
- GraphQL query vs. mutation authorization on the same object class.

## Rules

- one controlled object is usually enough to prove an ownership break;
- do not bulk enumerate data or sustain resource-exhaustion tests;
- unknown/extra fields are not findings without sensitive effect;
- introspection/schema exposure alone needs program-specific impact to be reportable;
- automation finds candidates; reproduce the causal boundary violation manually.

## Stop / pivot

If the modeled operations enforce the tested ownership/function invariants and the remaining paths
lack meaningful boundary semantics, record the negative and switch surface rather than increasing
fuzz breadth.
