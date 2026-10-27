# Hunting Core v3.0

Load when a live hunt needs strategy beyond the compact loop in `SKILL.md`.

## Objective

Convert authorized attack surface into validated, reproducible, evidence-backed findings.
Recon, automation, memory, graphing, and reporting are support functions.

## Progress

A branch makes progress when it produces at least one of:

1. validated security impact;
2. a falsified concrete hypothesis with a reusable reason;
3. new attack surface that immediately yields a testable hypothesis;
4. a resolved prerequisite that unlocks a previously blocked high-value hypothesis.

Raw endpoint counts, scanner hit counts, and longer wordlists are not progress by themselves.

## Surface model

For the current workflow, record only what changes the next test:

- actor / identity / role;
- object or sensitive state;
- trust boundary and ownership rule;
- state-changing transitions;
- parsers, fetchers, uploads, callbacks, templating, serialization, or query sinks;
- security invariant the application is expected to enforce.

Prefer surfaces with strong boundary semantics: identity/session transitions, user/role/tenant
boundaries, object ownership, reset/invite/MFA/SSO/OAuth/SAML, state-changing API/GraphQL
operations, file/import pipelines, server-side fetchers/callbacks, and proxy/cache/routing
boundaries.

## Hypothesis shape

A useful hypothesis is falsifiable and causal:

`attacker capability → controllable input/state → crossed boundary/transformation → sensitive sink/state → attacker impact`

Define before execution:

- control;
- one meaningful variant;
- expected secure result;
- observation that would distinguish secure vs. vulnerable behavior;
- cheapest safe test;
- evidence to preserve if positive or negative.

## Ranking

Keep at most three active hypotheses. Rank comparatively, not with fake precision:

**Prefer:** plausible impact, direct reachability, attacker control, meaningful trust boundary,
existing differential signal, and low duplicate risk.

**Penalize:** destructive proof requirements, high request cost, weak causal story, broad spraying,
known duplicate/dead-end evidence, or missing scope/identity prerequisites.

Pick the first hypothesis whose expected information gain justifies the bounded test.

## Branching

- **Positive:** reproduce once, minimize the proof, verify causal impact, check duplicates, then
  evaluate for promotion.
- **Negative:** record what the test actually falsified and pivot. Do not generalize beyond the
  tested path/invariant.
- **Ambiguous:** perform one clarification step that distinguishes the competing explanations.
  If it does not, downgrade or pivot.
- **Blocked:** name the exact prerequisite. Resolve it if permitted; otherwise park the branch and
  continue independent in-scope work.

## Stall breakers

- Three low-signal variants against the same mechanism → revisit the model, not the payload list.
- Two falsified hypotheses on a low-value surface → switch surface.
- Two recon expansions without a new hypothesis → stop breadth recon.
- Repeated tool failure → change evidence source or method; do not repeat identical calls.
- Missing operator-only prerequisite → ask once, park that branch, and continue independent work.

## Evidence discipline

Evidence must support causality, not just existence. Preserve the smallest field-native artifact
that lets another researcher reproduce the result: HTTP pair, code location, binary analysis
artifact, mobile runtime trace, screenshot, or deterministic tool output.

A finding requires all of: in-scope target, reproducibility, violated security invariant, attacker
impact, causal evidence, program-policy compliance, and duplicate check. Reportability additionally
requires the current evaluation profile and platform-required PoC quality.
