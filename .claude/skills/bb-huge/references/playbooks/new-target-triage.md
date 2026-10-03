# Playbook: new-target-triage

**Goal:** turn a fresh authorized target into a compact security model and the first ranked
hypotheses, not a maximal recon dump.

## Preconditions

- program brief/scope/policy read;
- existing recon summary checked;
- field selected;
- active testing allowed for the target.

## Stages

1. **Thin recon slice** — establish live application surfaces, stack clues, and meaningful
   workflows using `bb-recon.md`.
2. **Client/artifact slice** — inspect JS/mobile/source artifacts only enough to reveal hidden
   operations, version deltas, parsers/fetchers, or trust-boundary inputs.
3. **Security model** — list actors/roles, sensitive objects/state, trust boundaries, and
   state-changing transitions.
4. **Hypothesis generation** — use `hypothesis-recipes.md` Recipe A/B; keep up to three ranked
   hypotheses.
5. **Handoff** — send the best bounded experiment into the normal hunt loop or the matching focused
   playbook (authz/API/etc.).

## Aggregation

Persist assets/endpoints in the portal, but return to the lead only:
- top workflows;
- target model;
- up to three hypotheses;
- evidence refs;
- one recommended next experiment.

## Stop / pivot

- meaningful hypothesis exists → stop breadth recon and test;
- repeated inventory expansion without new hypothesis → switch surface/field;
- blocked by scope/policy/rate control → park active recon, continue offline/in-scope work;
- validated candidate emerges during recon → preserve evidence and enter evaluation rather than
  continuing enumeration for completeness.
