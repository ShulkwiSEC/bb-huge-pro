# Playbook: api-assessment

**Goal:** assess a discovered API (REST/GraphQL) for OWASP-API-Top-10 and auth breaks, tool-first.
**Owner:** lead dispatching api/graphql/auth hunters.

## Preconditions
- An API surface: Swagger/OpenAPI, `/api/`,`/v1/`, GraphQL endpoint, or mobile backend (from
  new-target-triage / js-recon-hunter). A session per role where the API needs auth
  (dispatch `identity-manager` if missing).

## Stages
1. **api-security-hunter** — grab the schema (`swagger.json`/`openapi.json`), enumerate versions
   (`ffuf` api wordlists), `arjun` for hidden fields. Test BOLA/BFLA across two accounts, mass
   assignment (`{"role":"admin"}`), excessive data exposure, rate/resource abuse, shadow/old versions.
2. **graphql-hunter** — if `/graphql`: `graphw00f` fingerprint, introspection dump (or `clairvoyance`
   if disabled), node/GID IDOR + mutation authz across two accounts, batching/alias cost.
3. **auth-hunter** — the API's tokens: JWT attacks (`jwt_tool`), key/secret handling, session model.

## Rules
- Non-destructive: no bulk data dumps for a PoC (one object proves BOLA), no sustained batching DoS
  (demonstrate the cost, don't hold it).
- Extra non-sensitive fields are not a bug; prove sensitive exposure or an authz break.

## Aggregation
Confirmed BOLA/BFLA/mass-assignment/data-exposure/mutation-authz → **confirm-and-report**.
Injection-through-arguments signal → hand to `injection-hunter`.

## Stop conditions
- Every object/function/mutation is authorization-checked, unknown fields ignored, responses
  minimized, batching capped → record the negative, move on.
