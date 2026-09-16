---
name: api-security/testing
description: >
  Load this sub-skill during Phases 2-11 of API security assessment — the actual
  vulnerability testing across all OWASP API Top 10 categories (Auth, BOLA, BFLA,
  BOPLA, Consumption, Business Flow, SSRF, Misconfig, Inventory, Property Fuzzing).
  The router covers the workflow; this covers HOW to test each category.
---

# Phase 2 — Authentication & Token Analysis (API2)

Before testing anything else, characterize how the API authenticates. Auth is the foundation — everything downstream depends on it.

**Identify the auth model:**

| Header / Body | Auth model | First test |
|---------------|------------|------------|
| `Authorization: Bearer eyJ...` | JWT | Decode header/payload, run `jwt_tool -t URL -tc Authorization -M at` |
| `Authorization: Bearer <opaque>` | Opaque OAuth/session token | Test entropy, expiration, revocation |
| `Authorization: Basic ...` | HTTP Basic | Test credential stuffing, default creds |
| `X-API-Key: ...`, `apikey=...` | API key | Check for key in URL (logged everywhere), test rate limiting per key |
| `Cookie: session=...` | Cookie session | Test API CSRF, cookie flags, session fixation |
| AWS sig v4 | IAM signing | Check if credentials leak in JS / git |
| `?token=...` (query string) | Token in URL | **Always a finding** — logged in proxies, CDNs, browser history |

**JWT-specific tests (API2):**
1. Decode header — note the `alg` and `kid`
2. **`alg=none` attack** — change `alg` to `none`, strip signature, send: `kali(command="jwt_tool -X a TOKEN")`
3. **HS256 brute-force** — if `alg=HS256`, try common keys: `kali(command="jwt_tool -C -d /usr/share/wordlists/seclists/Passwords/Common-Credentials/10-million-password-list-top-1000000.txt TOKEN")`
4. **RS256→HS256 confusion** — if `alg=RS256`, try re-signing with the public key as HMAC secret: `kali(command="jwt_tool -X k -pk public.pem TOKEN")`
5. **`kid` injection** — if `kid` header exists, try `kid=../../../dev/null`, `kid=' UNION SELECT 'AAAA`, `kid=/tmp/known-file`
6. **`jku`/`jwk`/`x5u` header injection** — try pointing these at attacker-controlled URLs returning a key the attacker holds
7. **Token expiration** — check `exp`, then sleep past it and try reusing — **most APIs do not validate `exp` correctly**
8. **Token revocation** — log out, then try reusing the token
9. **Algorithm confusion via `alg` array** — try `"alg": ["none", "HS256"]`
10. **Embedded JWK** — try adding a `jwk` header with an attacker-generated public key

**OAuth-specific tests (API2):**
1. **`redirect_uri` validation** — try `redirect_uri=https://attacker.com`, `https://target.com.attacker.com`, `https://target.com@attacker.com`, `https://target.com#@attacker.com`, path-relative bypasses
2. **`state` parameter** — verify it exists, is unguessable, and is validated server-side
3. **PKCE downgrade** — if PKCE is used, try omitting `code_verifier`
4. **Implicit flow on confidential clients** — if `response_type=token`, try `response_type=code` and vice versa
5. **Scope escalation** — request `scope=admin` or undocumented scopes during token exchange
6. **Refresh token rotation** — use a refresh token, then try the original one again — should be invalidated

**Generic auth tests:**
1. **Anonymous access** — for every authenticated endpoint, try removing the auth header entirely
2. **Token swap** — use a token from account A on account B's resources
3. **Header injection** — try `X-Original-URL`, `X-Rewrite-URL`, `X-Forwarded-User`, `X-Remote-User`, `X-Auth-User: admin`
4. **Token in URL leakage** — search server logs / proxy logs / Referer headers for tokens

---

# Phase 3 — BOLA: Broken Object Level Authorization (API1) — CORE LOOP

**This is the #1 API vulnerability and deserves the most attention.** Every endpoint that takes an object identifier must be tested for BOLA.

**Setup — two accounts is mandatory for thorough depth:**
- Account A: low-privilege user, ID `1001`, owns objects `2001, 2002`
- Account B: low-privilege user, ID `1002`, owns objects `2003, 2004`

**The BOLA test loop (run for every object-id-bearing endpoint):**

```
For each endpoint with an object ID parameter:
  1. As Account A, fetch own resource — get baseline (200 + own data)
  2. As Account A, fetch Account B's resource ID — should be 403/404, often 200
     → If 200 with B's data: BOLA confirmed
     → If 200 with empty/null data: leaky enumeration (weaker but still report)
  3. As anonymous, fetch the same — should be 401
  4. Test ID format variations:
     - Sequential integers: 1, 2, 3, ..., 9999
     - UUID prediction: collect 10 UUIDs, check for v1 (timestamp+MAC), v4 (random)
     - Encoded IDs: base64-decode, ROT13-decode, hex-decode
     - Negative/zero/MAX_INT
  5. Test nested IDOR:
     - GET /users/1001/orders/2003 (where 2003 belongs to user 1002)
  6. Test mass-id queries:
     - POST /api/users/batch with {"ids": [1001, 1002, 1003]}
  7. GraphQL node-by-id:
     - { node(id: "VXNlcjoxMDAy") { ... on User { email ssn } } }
```

**For every confirmed BOLA:**
```
report(action="finding", data={
  "title": "BOLA: Cross-tenant access on /api/v2/users/{id}",
  "severity": "high",
  "target": "https://TARGET/api/v2/users/1002",
  "description": "API1:2023 — Account A (id=1001, role=user) can fetch Account B (id=1002) full profile...",
  "evidence": "<raw request and response>",
  "tool_used": "http(action=\"request\", ...)"
})
```

---

# Phase 4 — BFLA: Broken Function Level Authorization (API5)

API5 is BOLA's vertical sibling: instead of accessing someone else's object, you access an admin function as a normal user.

**Find admin endpoints from spec / JS / kiterunner:**
- `/admin/*`, `/api/admin/*`, `/internal/*`, `/api/v1/admin/*`
- `/users/{id}/role`, `/users/{id}/permissions`, `/users/{id}/disable`
- `/billing/*`, `/payments/*`, `/refunds/*`
- `/feature-flags/*`, `/config/*`, `/audit-logs/*`

**Test loop:**

| Test | How | Finding if failed |
|------|-----|-------------------|
| Direct access as low-priv | GET /admin/users with user token | BFLA — admin function exposed to non-admin |
| Verb tampering | POST /api/users/1001/role with `{"role":"admin"}` | Self-promotion via verb tampering |
| Method override | `X-HTTP-Method-Override: PUT` on a GET endpoint | Method override bypass |
| Path traversal in params | GET /api/v1/admin/../users/1001 | Routing bypass |
| Trailing slash | /admin vs /admin/ vs //admin | WAF/router inconsistency |
| URL encoding | /%61dmin, /%2561dmin (double-encode) | Filter bypass |
| Case manipulation | /ADMIN, /Admin | Case-sensitive routing bypass |
| Header injection | `X-Forwarded-For: 127.0.0.1`, `X-Real-IP: 10.0.0.1` | IP allowlist bypass |

---

# Phase 5 — BOPLA: Mass Assignment & Excessive Data Exposure (API3)

API3 has two halves. Test both for every object-returning endpoint.

**Mass assignment (write-side):**

For every PATCH/PUT/POST that updates an object, try adding extra fields the spec doesn't list:

```
PATCH /api/v2/users/me
{
  "name": "test",
  "role": "admin",
  "isAdmin": true,
  "is_admin": true,
  "verified": true,
  "email_verified": true,
  "balance": 999999,
  "credit": 999999,
  "permissions": ["*"],
  "tenant_id": "victim-tenant",
  "owner_id": 1
}
```

Then re-fetch the object to see if any of those fields stuck.

**Mass assignment on authentication endpoints (login, register, password reset).**

Always send the extended field set to login, register, and password-reset endpoints:

```
POST /login
{
  "username": "user",
  "password": "user",
  "role": "admin",
  "isAdmin": true,
  "is_admin": true,
  "is_staff": true,
  "is_superuser": true,
  "tier": "premium",
  "verified": true,
  "mfa_enabled": false,
  "permissions": ["*"]
}
```

After login, check the session by calling `/profile`, or an admin-only route. If the session reflects injected values, **mass assignment at authentication time is confirmed**.

**Excessive data exposure (read-side):**

For every endpoint that returns an object, check the JSON response for fields the UI doesn't display:
- `password`, `password_hash`, `salt`, `mfa_secret`, `recovery_token`
- `internal_id`, `tenant_id`, `is_admin`, `permissions`, `roles`
- `created_by_ip`, `last_login_ip`, `risk_score`, `fraud_score`
- Stripe customer IDs, AWS access keys, third-party tokens

---

# Phase 6 — Unrestricted Resource Consumption (API4)

| Test | How | Limit if missing |
|------|-----|------------------|
| Per-IP rate limit | Send 100 rapid requests, count throttled responses | < 1 in 100 throttled = no limit |
| Per-token rate limit | Same, with auth token | Same |
| Per-endpoint rate limit | Same on a known-expensive endpoint | Same |
| Large request body | POST a 10MB JSON body | Server accepts → no body limit |
| Large array fields | POST `{"ids": [1,2,...,1000000]}` | Server processes → unbounded loop |
| Deep JSON nesting | `{"a":{"a":{"a":...100k...}}}` | Stack overflow / parser DoS |
| GraphQL query depth | `{ user { friends { friends { friends { ... 20 deep } } } } }` | No depth limit |
| GraphQL aliasing | `{ a:user(id:1){email} b:user(id:2){email} ... 1000 aliases }` | No alias limit |
| GraphQL batching | `[{query: "..."}, {query: "..."}, ... 1000]` | No batch limit |
| Regex DoS | Send `(a+)+$` against `aaaa...!` | Catastrophic backtracking |
| OTP/SMS endpoint abuse | Request password reset 1000 times | $$$ via SMS provider |

---

# Phase 7 — Sensitive Business Flow Abuse (API6)

API6 is the hardest to find with automation because it requires understanding the *purpose* of the API.

| Flow | Abuse pattern |
|------|---------------|
| Signup | Sign up 1000 accounts in parallel — no anti-automation |
| OTP login | Brute-force 6-digit OTP — usually no lockout per code |
| Coupon redeem | Apply same coupon twice via parallel requests (race condition) |
| Gift card purchase | Buy with one card, refund, keep the goods |
| Inventory hold | Add 10000 items to cart to deplete stock |
| Voting / polling | Vote 1000 times via parallel requests or by rotating accounts |
| Referral bonus | Self-refer via second account; refer fake accounts in a loop |
| Free trial | Sign up, cancel, sign up with same email + variations (`user+1@`, `user.1@`) |
| Price manipulation | Change `price`, `quantity`, `currency`, `discount` in checkout payloads |
| Negative quantity | Order -5 items → credit appears in account |

---

# Phase 8 — SSRF via API Parameters (API7)

APIs are full of URL parameters: webhooks, image proxies, PDF renders, OG previews, file imports, SAML IdP URLs, OAuth callback URLs.

**Find URL parameters from the spec / discovery:**
- Field names: `url`, `uri`, `webhook`, `callback`, `redirect`, `image`, `avatar`, `logo`, `import`, `source`, `endpoint`, `target`, `link`, `href`

**Test payloads:**

| Payload | What it tests |
|---------|---------------|
| `http://attacker.com/ssrf-test-<rand>` | Basic SSRF (check attacker logs) |
| `http://127.0.0.1`, `http://localhost` | Localhost access |
| `http://127.0.0.1:22`, `:6379`, `:11211`, `:9200` | Internal port scan |
| `http://169.254.169.254/latest/meta-data/` | AWS IMDSv1 |
| `http://169.254.169.254/latest/api/token` (PUT) | AWS IMDSv2 token request |
| `http://metadata.google.internal/computeMetadata/v1/` (with `Metadata-Flavor: Google`) | GCP metadata |
| `http://169.254.169.254/metadata/instance?api-version=2021-02-01` (with `Metadata: true`) | Azure IMDS |
| `gopher://127.0.0.1:6379/_INFO` | Gopher → Redis |
| `file:///etc/passwd` | File scheme |
| `dict://127.0.0.1:11211/stat` | Dict → Memcached |
| DNS rebinding via `2130706433.attacker.com` (resolves to 127.0.0.1) | DNS-based bypass |

For blind SSRF, set up a Burp Collaborator or interactsh listener:
```
kali(command="interactsh-client -n 1")
```

---

# Phase 9 — Security Misconfiguration (API8)

| Test | How | Finding if failed |
|------|-----|-------------------|
| Verbose errors | Send malformed JSON, malformed auth — check for stack traces | Verbose error disclosure |
| Debug endpoints | Probe `/debug`, `/__debug__`, `/?debug=1` | Debug endpoint exposed |
| Default credentials | Try `admin:admin` on the API auth endpoint | Default credentials |
| Unauthenticated metrics | `/metrics`, `/prometheus`, `/api/health/detail` | Metrics exposure |
| Spring Boot Actuator | `/actuator/env`, `/actuator/heapdump`, `/actuator/jolokia` | Actuator misconfiguration (often RCE via Jolokia) |
| Open CORS | `Origin: https://evil.com` → check response | Open CORS with credentials |
| Default API documentation in prod | `/swagger-ui` accessible without auth | Spec exposure |

```
scan(tool="nuclei", target="https://TARGET", options={"templates": "exposures,misconfiguration,default-logins"})
```

---

# Phase 10 — Improper Inventory (API9) & Unsafe Consumption (API10)

**API9 — Inventory drift:**

Compare every endpoint across versions:
- `/api/v1/users/1` vs `/api/v2/users/1` — does v1 still work? Is it less hardened?
- Check `staging.target.com`, `dev.target.com`, `internal-api.target.com` — same endpoints, less protection?

```
kali(command="for v in v0 v1 v2 v3 internal admin legacy beta test; do echo \"--- $v ---\"; curl -s -o /dev/null -w '%{http_code} ' https://TARGET/api/$v/users/1; done")
```

**API10 — Unsafe consumption:**

Look for endpoints that fetch URLs or import from third-party APIs (Stripe webhooks, GitHub webhooks, OAuth provider responses). Test: send malformed/unexpected data from the third-party direction — does the target validate it?

If chained from `/codebase`, search for patterns: `requests.get(user_supplied_url)`, `axios.get(user_data.url)`, `fetch(req.body.callback)`.

---

# Phase 11 — Property Fuzzing (thorough only)

**schemathesis (best for OpenAPI):**
```
kali(command="schemathesis run https://TARGET/openapi.json --base-url https://TARGET --header 'Authorization: Bearer TOKEN' --checks all --hypothesis-max-examples=50 --hypothesis-deadline=5000")
```

**restler-fuzzer (best for stateful sequences):**
```
kali(command="restler compile --api_spec /tmp/openapi.json && restler test --grammar_file ./Compile/grammar.py --dictionary_file ./Compile/dict.json --settings ./Compile/engine_settings.json")
```

**openapi-fuzzer:**
```
kali(command="openapi-fuzzer run -s /tmp/openapi.json -u https://TARGET")
```

For every crash / 500 / schema mismatch, save the request and verify manually.
