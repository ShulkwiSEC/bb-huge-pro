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

## Shared human/agent learning loop

Inconclusive knowledge recalls remain auditable in the graph but are omitted from `bb_graph_learning_context`, so usefulness ratings and action outcomes stay visible.

Use `bb_graph_learning_context` before a hunt session or consequential next action to retrieve a bounded, balanced sample of program-scoped feedback. Action and review outcomes are prioritized so frequent knowledge ratings do not crowd them out. Apply relevant lessons while preserving uncertainty and disagreement. When a human previews a knowledge recall in the portal, rate each hit useful/not useful so the reason is available to later sessions. Use `bb_graph_query` before broad recon reads to trace the program's current evidence, assets,
identities, observations, hypotheses, findings, webhooks, and prior hunt decisions. If a graph search
returns multiple candidates, inspect and choose the exact node; do not infer a relationship from the
ambiguous match. After a meaningful skill or knowledge recall, record whether it was used and why with
`bb_graph_record_learning`. For each `next_action`, write a concrete bounded action, set outcome/status
to `recommended`, and link its triggering node. Afterward record `action_outcome` against that node;
use `hypothesis_outcome` for a hypothesis verdict.
Include owner/status/run reference and what the result falsified or confirmed. Query `bb_graph_review_queue` to inspect pending inferred links before relying on them as facts, and record correct, incorrect, or corrected
relationships with their evidence (a `corrected` relationship is human-only; agent verdicts are stored as `agent_reviewed`
and never raise confidence). A corrected relationship is additive: preserve the original claim
and add the human-verified link. Use `bb_graph_contradictions` to inspect conflicting review history;
the newest recorded review is the current graph state, but it is not proof that review is correct.
Use `bb_graph_unlinked_nodes` to find possible evidence-link gaps;
inspect source records before proposing a relationship. Treat prior feedback as guidance, not proof; verify each new claim
against its own source evidence. Never include credentials, tokens, session contents, PII, or raw
callback payloads in graph events.

## Chains from the graph
Hypothesis shape `attacker capability -> broken boundary -> impact` maps onto the hunt graph: a leak that
satisfies another endpoint's required parameter is a chain (`bb_graph_query mode=chains`). The graph never
invents impact: a chain without an outcome is open-ended until a hypothesis states one (`impact_hypothesis`,
`attack_path = "username -> uuid -> recover/confirm"` also raises the requirement's confidence). Inferred hops
cap at 0.70 confidence; a chain is a lead, not a finding, until you replayed each inferred hop and recorded the
verdict with `bb_graph_record_learning relation_review`.
