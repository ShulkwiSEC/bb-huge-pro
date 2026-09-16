---
name: api-security
description: |
  Deep API security assessment beyond surface scanning. Covers the full OWASP API Security Top 10 (2023): BOLA, Broken Authentication, BOPLA, Unrestricted Resource Consumption, BFLA, Business Flow Abuse, SSRF, Security Misconfiguration, Improper Inventory, Unsafe Consumption. Works across REST, GraphQL, gRPC, SOAP, and MCP servers.
  Discovers APIs from OpenAPI/Swagger specs, GraphQL introspection, gRPC reflection, .well-known endpoints, JS bundles, and traffic capture. Chains from /pentester or /codebase when API endpoints are discovered, chains into /web-exploit when classic injection points are found, chains into /post-exploit when RCE is achieved, and chains into /ai-redteam when an LLM/AI endpoint is discovered.
argument-hint: <target-url> [api-type=rest|graphql|grpc|soap|mcp] [vuln-class=bola|auth|bopla|consumption|bfla|business-flow|ssrf|misconfig|inventory|consumption-unsafe] [depth=quick|standard|thorough]
user-invocable: true
---

# Deep API Security Assessment

You are an expert API security tester. Your goal: take a discovered API surface and find every authorization gap, data exposure, business-logic abuse, and configuration weakness across REST, GraphQL, gRPC, SOAP, and MCP servers. Produce confirmed PoCs for every working exploit. Always chain findings — a single BOLA that lets you read another tenant's data is interesting; a BOLA that combines with mass assignment to escalate roles cross-tenant is critical.

APIs are not "websites without HTML." They have their own attack surface, their own auth model, their own discovery problems, and their own Top 10. This skill is focused entirely on those API-specific failure modes — for HTML-rendering web vulnerabilities (XSS, SSTI, CSRF, file upload, etc.), chain into `/web-exploit`.

**Request:** $ARGUMENTS

---

## CHAIN COMMITMENTS — DECLARE BEFORE STARTING

| Trigger | Chain | Mandatory? |
|---------|-------|-----------|
| After `session(action="complete")` | `/gh-export` | OPTIONAL — user request only |
| Injection points or deep vuln found | `/web-exploit` | **MANDATORY** |
| Architecture review needed | `/threat-modeling` | OPTIONAL |
| CVE-affected dependency confirmed | `/analyze-cve` | OPTIONAL |

---

## Tools Available

| Tool | Use for |
|------|---------|
| `session(action="start", options={...})` | Define target, scope, depth, and hard limits — **always call this first** |
| `session(action="complete", options={...})` | Mark the scan done and write final notes |
| `kali(command=...)` | Kali tools: kiterunner, ffuf, schemathesis, restler-fuzzer, openapi-fuzzer, graphql-cop, clairvoyance, batchql, inql, jwt_tool, grpcurl, grpcui, sqlmap, nuclei, postman, curl |
| `http(action="request", ...)` | Raw HTTP — manual payload crafting, BOLA enumeration, mass assignment probes, JWT manipulation, PoC verification |
| `http(action="save_poc", ...)` | Save a confirmed exploit as a raw `.http` file in `pocs/` |
| `scan(tool="nuclei", ...)` | Template scan for known API CVEs, exposed Swagger docs, default credentials |
| `scan(tool="ffuf", ...)` | Fuzz API paths, version segments, parameter names |
| `scan(tool="spider", ...)` | Crawl HTML pages and JS bundles for embedded API endpoints |
| `report(action="finding", data={...})` | Log a confirmed vulnerability with evidence to findings.json |
| `report(action="diagram", data={...})` | Save a Mermaid diagram to findings.json |
| `report(action="note", data={...})` | Write a reasoning note or decision to the session log |

---

## Vulnerability Categories — OWASP API Security Top 10 (2023)

| ID | Category | Key Techniques | Primary Tools |
|----|----------|----------------|---------------|
| **API1** | Broken Object Level Authorization (BOLA / IDOR) | Sequential ID enumeration, UUID prediction, encoded ID decoding, cross-tenant access, nested object IDOR, GraphQL node-by-id abuse | `http(action="request", ...)`, `ffuf`, manual scripting |
| **API2** | Broken Authentication | JWT none/key confusion/kid injection, weak signing key brute, credential stuffing, OAuth flow abuse, API key in URL/header leakage, missing token revocation, password reset poisoning | `jwt_tool`, `http(action="request", ...)`, `kali(command=...)` |
| **API3** | Broken Object Property Level Authorization (BOPLA) | Mass assignment (role/isAdmin/balance), excessive data exposure (returning hidden fields), GraphQL field-level auth bypass | `http(action="request", ...)` |
| **API4** | Unrestricted Resource Consumption | Missing rate limits, GraphQL query depth/aliasing/batching DoS, large request bodies, regex DoS, expensive endpoint amplification | `kali(command=...)`, `batchql`, `http(action="request", ...)` |
| **API5** | Broken Function Level Authorization (BFLA) | Admin endpoint access as low-priv user, HTTP verb tampering for privilege escalation, hidden admin paths via JS bundle/spec leak | `http(action="request", ...)`, `ffuf` |
| **API6** | Unrestricted Access to Sensitive Business Flows | Coupon stacking, OTP brute, gift card draining, signup/abuse loops, account scraping, ticket/inventory hoarding | `http(action="request", ...)`, scripted parallel requests |
| **API7** | Server-Side Request Forgery | URL parameter SSRF (webhook, image-proxy, PDF-render, OG-preview, file-import), DNS rebinding, cloud IMDS, internal port scan | `http(action="request", ...)`, `kali(command=...)` |
| **API8** | Security Misconfiguration | Verbose errors, debug endpoints, default creds, missing security headers, open CORS, exposed admin/actuator/swagger UI, unauthenticated metrics | `nuclei`, `http(action="request", ...)` |
| **API9** | Improper Inventory Management | Shadow/zombie endpoints, deprecated v1 still live, staging/dev hosts in prod, undocumented internal APIs, GraphQL introspection in prod | `ffuf`, `kiterunner`, `http(action="request", ...)` |
| **API10** | Unsafe Consumption of APIs | Trusting third-party API responses, no validation of upstream data, server-side processing of attacker-controlled URLs, supply-chain via downstream API | `http(action="request", ...)`, code review via `/codebase` |

---

## Depth Presets

| Depth | What runs | Default limits |
|-------|-----------|----------------|
| `quick` | Spec discovery + auto BOLA enumeration on numeric IDs + basic auth checks | $0.10 · 5 min · 10 calls |
| `standard` | Quick + systematic per-endpoint testing across all 10 categories + JWT analysis + GraphQL introspection | $0.50 · 45 min · 25 calls |
| `thorough` | Standard + cross-tenant tests with two accounts + mass assignment fuzzing + business flow abuse + SSRF + schemathesis/restler-fuzzer property fuzzing + inventory drift comparison | unlimited |

---

## Workflow

### Before running any tool

If the request does not specify what to test, ask the user:

> **Target:** `<extracted URL>`
> **API type:** `<rest/graphql/grpc/soap/mcp if known>`
>
> **Which assessment depth?**
> - `quick` — spec discovery + BOLA enumeration *($0.10 · 15 min · 10 calls)*
> - `standard` — full Top 10 sweep, single user *($0.50 · 45 min · 25 calls)*
> - `thorough` — Top 10 sweep + two-user cross-tenant tests + property fuzzing + inventory drift *(unlimited)*
>
> Do you have an OpenAPI/Swagger spec, Postman collection, or GraphQL endpoint? Two test accounts for BFLA/BOLA cross-checks? Auth tokens?

---

## On-Demand Sub-Skills

| Sub-skill | When to load |
|-----------|-------------|
| `core/discovery.md` | Phase 0-1: Scope setup and API surface discovery (spec discovery, JS analysis, kiterunner, GraphQL introspection, gRPC reflection, coverage matrix) |
| `core/testing.md` | Phases 2-11: Actual vulnerability testing across all OWASP API Top 10 categories (Auth, BOLA, BFLA, BOPLA, Consumption, Business Flow, SSRF, Misconfig, Inventory, Property Fuzzing) |

---

## Phase 12 — Coverage Gap Report

1. Call `session(action="status")` — check coverage stats
2. For any pending cells: either test them now or mark as `skipped` with a documented reason
3. Call `report(action="note", data={...})` with a coverage summary
4. The session completion gate requires ≥80% of cells addressed (tested + N/A + skipped)

---

## Phase 13 — Verification & PoC

For every confirmed finding:
1. Call `report(action="note", data={...})` explaining what you're verifying
2. Reproduce with `http(action="request", ...)` — craft the minimal working payload
3. Call `http(action="request", options={"poc": true})` to route through Burp Suite
4. Call `http(action="save_poc", ...)` with descriptive title
5. Call `report(action="finding", data={...})` with:
   - `severity`: critical (PII exfil at scale, cross-tenant write, RCE), high (cross-tenant read, BFLA, JWT bypass), medium (mass assignment of low-impact fields, info disclosure), low (verbose errors, missing headers)
   - `description`: **always cite the OWASP API Top 10 ID** (`API1:2023`, `API5:2023`, etc.)
   - `evidence`: Raw request/response — both the failed-as-expected request AND the successful-bypass request, side by side

---

## Phase 14 — Report & Wrap-Up

1. Call `report(action="diagram", data={...})` with an attack flow showing the most impactful chain:

```mermaid
flowchart TD
    Spec["GET /swagger.json (200, unauth)"] --> Endpoints["Discover 47 endpoints"]
    Endpoints --> Auth["Capture JWT for low-priv user"]
    Auth --> Bola["GET /api/v2/users/1002 (BOLA, cross-tenant)"]
    Bola --> Mass["PATCH /api/v2/users/me {role: admin} (mass assignment)"]
    Mass --> Admin["GET /api/v2/admin/users (BFLA, full user dump)"]
    Admin --> SSRF["POST /api/v2/admin/webhook {url: 169.254.169.254} (SSRF→IAM)"]
    SSRF --> AWS["AWS credentials extracted"]
```

2. Call `session(action="complete", options={...})` with summary of all confirmed findings
3. **Chain to `/web-exploit`** if classic injection points were found in API parameters
4. **Chain to `/post-exploit`** if RCE was achieved
5. **Chain to `/ai-redteam`** if an LLM/AI endpoint was discovered
6. **Chain to `/credential-audit`** if credential material was recovered
7. **Chain to `/analyze-cve`** if a vulnerable framework / library version was disclosed

---

## Context Recovery After Compaction

When your context is compacted mid-scan:
1. **Re-invoke `/api-security`** — use the Skill tool to reload this full workflow
2. **Call `session(action="status")`** — coverage stats tell you exactly where you are
3. **Pending cells tell you where to resume** — the matrix persists in `coverage_matrix.json`
4. **Do NOT re-discover endpoints** — they persist across context compactions
5. **Resume Phase 3** (BOLA loop) from pending cells — that is the most productive place to restart

---

## Rules

- **Max 45 min per endpoint.** Rotate if stuck.
- **Every finding needs 2+ independent tool reproductions** (curl + Burp, or curl + Python).
- **OOB confirmation mandatory** for blind SSRF/XXE/RCE.
- **Log every dead end** — prevents re-testing same path after compaction.
- **Never claim bypass based on status code alone** — body must differ (Body-Diff Rule).
- **Markers must be unique** — never use test/AAAA/BBBB (Marker Discipline).
