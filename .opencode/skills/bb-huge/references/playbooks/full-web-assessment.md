# Playbook: full-web-assessment

**Goal:** route a ranked web surface through a small number of high-information hypotheses. This is
not a mandate to run every vulnerability class against every endpoint.

## Preconditions

- canonical scope/policy established;
- at least one live workflow/surface modeled;
- required controlled identity/session available for authenticated hypotheses;
- existing work checked.

## Route from surface signal to hypothesis owner

| Observed signal | Likely route |
|---|---|
| ownership/role/tenant boundary | access-control specialist / authz recipe |
| login/reset/MFA/session/token behavior | auth specialist |
| OAuth/OIDC/SAML workflow | oauth-sso specialist |
| URL-fetch/webhook/import callback | server-side-fetch/SSRF specialist |
| upload/import/path/file handling | file/parser specialist |
| API/OpenAPI/mobile backend | API specialist |
| GraphQL endpoint/schema | GraphQL specialist |
| checkout/quota/redemption/approval | business-logic/race specialist |
| proxy/cache/routing differential | cache/smuggling specialist |
| reflected/stored browser-executed input | XSS specialist |
| source/sink signal involving query/template/command/XML | injection specialist |

Dispatch only when a falsifiable claim exists. Otherwise use `hypothesis-recipes.md` first.

## Per-branch contract

Each owner receives:
- exact in-scope target/workflow;
- identity label/role;
- one hypothesis + expected invariant;
- control and one variant or a plan to create them;
- stop condition;
- required evidence refs and verdict.

Automation discovers leads; causal reproduction decides the branch.

## Parallelism

Run at most three independent branches by default. Do not parallelize multiple variants of the same
hypothesis; that destroys causal clarity and duplicates evidence.

## Stop / pivot

- positive → reproduce/minimize/prove impact → confirm-and-report;
- negative → record exact falsification and choose a different mechanism/surface;
- ambiguous → one disambiguation test;
- three noisy variants on same mechanism → revisit the model rather than expanding payloads.
