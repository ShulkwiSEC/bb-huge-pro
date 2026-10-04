# Playbook: authz-sweep

**Goal:** test one authenticated workflow's ownership, role, or tenant invariant using controlled
identities and minimal state-changing impact.

## Preconditions

- workflow and expected authorization policy are known;
- two controlled identities/roles exist when cross-user/tenant impact is claimed;
- sessions are saved under distinct labels;
- target action is in scope and allowed.

If a second identity cannot be obtained under program rules, do not claim cross-user impact. Park
that branch or test a different invariant.

## Matrix

For the smallest useful set of actions, compare:
- actor identity/role;
- object owner/tenant;
- read vs. write/state-change;
- expected decision;
- actual decision/evidence ref.

Change one dimension at a time. Prefer a controlled “victim” account owned by the researcher.

## Branches

1. **Object ownership / tenant isolation** — same function, different controlled owner/tenant.
2. **Function/role authorization** — same action, weaker controlled role.
3. **Session lifecycle** — login/logout/reset/recovery/MFA/session invalidation invariants.
4. **SSO boundary** — OAuth/OIDC/SAML state, redirect, audience/issuer, or account-linking invariants
   only when that flow exists.

## Evidence rule

A cross-account success needs both the control and cross-boundary variant. Avoid modifying or
collecting data from uncontrolled users; demonstrate with controlled objects/accounts.

## Stop / pivot

- consistent enforcement for the tested matrix → record negative for that workflow only;
- invariant violation → reproduce/minimize → evaluation;
- ambiguous role/ownership semantics → resolve policy or run one disambiguating request.
