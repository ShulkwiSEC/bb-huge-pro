---
name: api-security/discovery
description: >
  Load this sub-skill during Phase 0-1 of API security assessment — scope setup
  and API surface discovery (spec discovery, JS bundle analysis, kiterunner,
  version drift, GraphQL introspection, gRPC reflection, coverage matrix registration).
  The router covers the testing workflow; this covers finding the attack surface.
---

# Phase 0 — Scope & Setup

0. Call `session(action="start", options={...})` with target URL, depth, and limits
1. Call `report(action="dashboard", data={"port": 7777})` — live findings tracker
2. Call `report(action="note", data={...})` — record target, API type, known endpoints, auth state, available test accounts

---

# Phase 1 — API Surface Discovery

The single biggest mistake in API testing is testing only what you were given. Most APIs leak their full surface in 3-5 well-known places — find them ALL before testing anything.

**Step 1a — Spec & doc discovery (always run):**

| Path | What it reveals |
|------|-----------------|
| `/swagger.json`, `/swagger.yaml` | OpenAPI 2.0 spec |
| `/openapi.json`, `/openapi.yaml`, `/v3/api-docs` | OpenAPI 3.x spec |
| `/swagger-ui.html`, `/swagger/`, `/api-docs/`, `/docs/`, `/redoc/` | Interactive doc UIs (often unauthenticated) |
| `/api/swagger`, `/api/v1/swagger`, `/api/v2/swagger` | Versioned spec |
| `/.well-known/openapi`, `/.well-known/api-catalog` | RFC 9727 API catalog |
| `/postman.json`, `/collection.json` | Postman collection export |
| `/graphql`, `/api/graphql`, `/v1/graphql`, `/query` | GraphQL endpoint |
| `/graphiql`, `/playground`, `/altair` | GraphQL IDEs (often unauthenticated) |
| `/grpc`, `/grpc-web`, `/twirp` | gRPC / gRPC-Web / Twirp endpoints |
| `/actuator`, `/actuator/mappings`, `/actuator/env` | Spring Boot Actuator (lists every endpoint) |
| `/_routes`, `/__routes__`, `/api/_routes` | Framework route dumps |
| `/sitemap.xml`, `/robots.txt` | Sometimes lists API paths |

```
http(action="request", url="https://TARGET/swagger.json")
http(action="request", url="https://TARGET/openapi.json")
http(action="request", url="https://TARGET/v3/api-docs")
http(action="request", url="https://TARGET/graphql", method="POST", body='{"query":"{__schema{types{name}}}"}')
http(action="request", url="https://TARGET/actuator/mappings")
```

**Step 1b — JS bundle & HTML scraping:**

Front-end JS often contains the complete API surface as `fetch(...)` and `axios.get(...)` calls. Most production sites also contain hardcoded API base URLs and version numbers.

```
kali(command="curl -sL https://TARGET/ | grep -oE '/(api|v[0-9])/[a-zA-Z0-9_/-]+' | sort -u")
kali(command="curl -sL https://TARGET/main.js https://TARGET/app.js https://TARGET/bundle.js 2>/dev/null | grep -oE '\"/[a-zA-Z0-9_/-]+\"' | sort -u")
```

For SPAs: download every JS bundle linked from the HTML and grep for `fetch(`, `axios.`, `XMLHttpRequest`, `apiBase`, `endpoint:`, `url:`. JS bundles are the #1 source of undocumented endpoints.

**Step 1c — Wordlist-based path fuzzing (kiterunner):**

```
kali(command="kr brute https://TARGET/ -w /usr/share/wordlists/seclists/Discovery/Web-Content/api/api-endpoints.txt -A=apiroutes-220828 -x 10")
```

`kiterunner` is purpose-built for API discovery — unlike ffuf/gobuster it sends method+content-type combinations from a route DB, not just GETs.

Fallback if kiterunner unavailable:
```
scan(tool="ffuf", target="https://TARGET/FUZZ", options={"wordlist": "api-endpoints.txt"})
scan(tool="ffuf", target="https://TARGET/api/v1/FUZZ", options={"wordlist": "api-endpoints.txt"})
scan(tool="ffuf", target="https://TARGET/api/v2/FUZZ", options={"wordlist": "api-endpoints.txt"})
```

**Step 1d — Version drift discovery (API9):**

For every endpoint found at `/api/v2/foo`, also probe `/api/v1/foo`, `/api/v0/foo`, `/api/foo`, `/api/internal/foo`, `/api/staging/foo`, `/api/test/foo`, `/api/legacy/foo`. **Older versions are almost always less hardened** — this is the single most productive gap in modern APIs.

```
http(action="request", url="https://TARGET/api/v1/users/1")
http(action="request", url="https://TARGET/api/v0/users/1")
http(action="request", url="https://TARGET/api/internal/users/1")
```

**Step 1e — GraphQL introspection (MANDATORY — always probe, even when not told):**

**Always probe these paths unconditionally**, regardless of whether GraphQL was mentioned:
```
http(action="request", url="https://TARGET/graphql", method="POST", body='{"query":"{__schema{queryType{name}}}"}')
http(action="request", url="https://TARGET/api/graphql", method="POST", body='{"query":"{__schema{queryType{name}}}"}')
http(action="request", url="https://TARGET/v1/graphql", method="POST", body='{"query":"{__schema{queryType{name}}}"}')
http(action="request", url="https://TARGET/query", method="POST", body='{"query":"{__schema{queryType{name}}}"}')
```

If ANY probe returns a valid GraphQL response (even if introspection is disabled — `{errors:[{message:"..."}]}` is still GraphQL), **IMMEDIATELY register the endpoint in the coverage matrix**:
```
report(action="coverage", data={
  "type": "endpoint",
  "path": "/graphql",
  "method": "POST",
  "params": [{"name": "query", "type": "body_json", "value_hint": ""}, {"name": "variables", "type": "body_json", "value_hint": ""}],
  "discovered_by": "manual_probe",
  "auth_context": "none"
})
```

If introspection is disabled, use clairvoyance for blind schema recovery:
```
kali(command="clairvoyance https://TARGET/graphql -o /tmp/schema.json")
```

**Full introspection query:**
```
http(action="request", url="https://TARGET/graphql", method="POST",
     headers={"Content-Type": "application/json"},
     body='{"query":"query IntrospectionQuery { __schema { queryType { name } mutationType { name } subscriptionType { name } types { ...FullType } directives { name description locations args { ...InputValue } } } } fragment FullType on __Type { kind name description fields(includeDeprecated: true) { name description args { ...InputValue } type { ...TypeRef } isDeprecated deprecationReason } inputFields { ...InputValue } interfaces { ...TypeRef } enumValues(includeDeprecated: true) { name description isDeprecated deprecationReason } possibleTypes { ...TypeRef } } fragment InputValue on __InputValue { name description type { ...TypeRef } defaultValue } fragment TypeRef on __Type { kind name ofType { kind name ofType { kind name ofType { kind name ofType { kind name ofType { kind name ofType { kind name ofType { kind name } } } } } } } }"}')
```

If introspection is disabled (returns "GraphQL introspection is not allowed"):
```
kali(command="clairvoyance https://TARGET/graphql -w /usr/share/wordlists/seclists/Discovery/Web-Content/graphql.txt")
```

**Step 1e-ii — Query every field on every type (not just what the UI uses).**

The UI is a liar. It filters which fields it renders; the schema doesn't. Once you have the schema, **build a query that selects every scalar field on every object type** and run it. Look especially for fields named:
- `flag`, `secret`, `password`, `password_hash`, `salt`, `mfa_secret`, `recovery_token`, `api_key`, `token`
- `is_admin`, `isAdmin`, `role`, `permissions`, `internal_notes`, `fraud_score`, `risk_score`
- `email`, `phone`, `ssn`, `address`, `credit_card`, `iban` (for PII leaks)
- Any field beginning with `_` or `internal_`

**Step 1e-iii — Try every argument, even undocumented ones.**

GraphQL resolvers often accept arguments the UI never uses:
- Boolean arguments like `is_admin`, `include_deleted`, `show_hidden`, `bypass_filter` are frequent backdoors
- JSON-string arguments parsed via `json.loads()` + `filter(**dict)` are **kwargs-splat NoSQLi** — inject `{"is_admin": true}` or operator injection `{"username__ne": null}`, `{"$gt": ""}`
- Pagination/sort args (`sort=`, `order_by=`, `filter_by=`) often accept raw SQL or ORM field names

Example of kwargs-splat injection (mongoengine):
```graphql
query {
  users(search: "{\"is_admin\": true}") {
    username
    email
  }
}
```

**Step 1f — gRPC reflection (if gRPC endpoint found):**

```
kali(command="grpcurl -plaintext TARGET:443 list")
kali(command="grpcurl -plaintext TARGET:443 list <service>")
kali(command="grpcurl -plaintext TARGET:443 describe <service>.<method>")
```

If reflection is disabled, look for `.proto` files in JS bundles or GitHub repos. Without protos you cannot meaningfully test gRPC — escalate to source code review (`/codebase`) if available.

**Step 1g — Register everything in the coverage matrix:**

```
report(action="coverage", data={
  "type": "endpoint",
  "path": "/api/v2/users/{id}",
  "method": "GET",
  "params": [
    {"name": "id", "type": "path", "value_hint": "integer"}
  ],
  "discovered_by": "openapi-spec",
  "auth_context": "user-token"
})
```

Param type values: `path`, `query`, `body_form`, `body_json`, `header`, `cookie`
Each registration auto-generates BOLA, BFLA, BOPLA, SSRF, injection, and consumption test cells.

Call `report(action="note", data={...})` with total endpoints and cells registered. Always include the **source** of discovery (spec / JS / kiterunner / version drift) so you can prove inventory completeness in the report.
