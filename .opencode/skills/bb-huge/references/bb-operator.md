# bb-operator — field-aware hunting strategy

Use when choosing what to test next inside an initialized, authorized bb-huge program.
`SKILL.md` is authoritative for scope/evidence state; this file expands target and session strategy.

## Field dispatch

| Field | First useful model | Typical evidence |
|---|---|---|
| `web` | workflows, identities, endpoints, trust boundaries | HTTP pairs, browser evidence |
| `mobile` | client trust, exported components, backend/API coupling | static + runtime mobile artifacts |
| `binary` | input surfaces, privilege boundary, parser/IPC behavior | disassembly/dynamic-analysis artifacts |
| `source_code` | source → validation/authz → sink/state | file:line chain + bounded runtime/unit proof |

Load the matching methodology only after the field is known.

## Session strategy

### 1. Preflight

Confirm:
- program and current scope/policy;
- testing window/rate constraints;
- identity/session available for the workflow;
- prior observations/hypotheses/findings and recorded dead ends.

If target execution is not authorized yet, stay with offline analysis/initialization.

### 2. Thin-slice recon

Recon exists to create hypotheses, not to maximize inventory.

For web targets, a useful first slice usually establishes:
- live application surface and major hosts already known to be in scope;
- stack/framework clues that affect testing;
- authentication/role/tenant model;
- state-changing workflows and interesting API/client artifacts.

Stop breadth recon as soon as one live surface supports a meaningful hypothesis. Return to recon
later only to answer a specific question or after the current hypotheses are falsified.

### 3. Model the workflow

Write the expected security invariant before choosing a vulnerability class:
- who may perform the action;
- which object/state belongs to whom;
- which role/tenant/origin is trusted;
- which server-side value must not be client-controlled;
- which sequence or freshness rule must hold.

### 4. Create and rank hypotheses

Use `hunt-engine.md` and, when needed, `hypothesis-recipes.md`. Maintain at most three active
hypotheses. Favor strong boundary semantics and cheap discriminating tests over generic spraying.

### 5. Execute one bounded experiment

Use a baseline/control and change one meaningful variable. Preserve the field-native evidence
immediately. Automation may discover candidates; manual/causal validation decides findings.

### 6. Decide and pivot

- positive → reproduce/minimize/prove impact/check duplicate/evaluate;
- negative → record exact falsification and choose a new mechanism/surface;
- ambiguous → one disambiguation step;
- blocked → name prerequisite, park branch if necessary, continue independent work.

### 7. Document only after evidence maturity

A platform-ready report is downstream of technical validation. Reporting should not harden a weak
claim into a “finding.” Preserve draft versions and keep technical validity separate from platform
severity/eligibility decisions.

## Target selection signals

Prefer surfaces that combine reachable attacker control with a meaningful boundary:
- identity/session lifecycle and role/tenant separation;
- ownership-bearing objects and state-changing actions;
- recovery/invite/MFA/SSO/OAuth/SAML workflows;
- APIs/GraphQL/mobile backends with version or role differences;
- uploads/imports/parsers and server-side fetch/callback features;
- checkout/quota/redemption/approval workflows;
- proxy/cache/routing boundaries;
- source paths where user-controlled data reaches a privileged decision or sensitive sink.

A “new” hostname is not high-value merely because it is new. A high CVSS label from a tool is not
priority without a plausible path and in-scope impact.

## Duplicate avoidance

Before deepening a branch:
1. check existing work by target, workflow, CWE/class, and invariant;
2. read only the closest matching prior evidence/dead-end;
3. if the same root cause exists, enrich that record rather than creating a new one;
4. if the mechanism differs, record why it is distinct.

## Session success criteria

A productive session ends with one or more of:
- validated impact with reproducible evidence;
- a falsified hypothesis and reason future agents can reuse;
- a newly mapped surface plus a concrete next hypothesis;
- a resolved prerequisite that unlocks a high-value branch.

Do not measure session quality by request count, scanner findings, or number of enumerated assets.
