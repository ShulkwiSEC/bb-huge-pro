---
title: Real Hunt Cases & Results
description: Concrete vulnerability chains, real confirmed finding classes, business-logic captures, and 70-minute multi-agent hunt workflows achieved with BB-Huge Pro.
tags:
  - Guide
  - Case Studies
  - Knowledge Graph
  - Harness
---

# Real Hunt Cases & Results

What does **BB-Huge Pro** actually produce on real targets and end-to-end benchmarks? Below are concrete hunt traces, graph-inferred exploit chains, and confirmed vulnerability classes captured in the workbench.

---

## Cross-Host Account Takeover via Graph Inference + `combinator-hunter`

Single-class scanners miss multi-step chains because each piece looks low-severity on its own. Here is the exact end-to-end chain verified in `tests/test_graph_infer.py` and `tests/test_graph_kg.py`:

1. **Host 1 (`api.acme-demo.test`) — Unauthenticated Profile Lookup:**
   Recon and `js-recon-hunter` capture `GET api.acme-demo.test/v2/profile/lookup?username=...` returning a user's internal `uuid`.
   The graph records an observed data-flow fact:
   ```text
   endpoint:GET api.acme-demo.test/v2/profile/lookup
     ──[ LEAKS_FIELD_FROM_INPUT {input: "username", leaks: "uuid"} · conf 0.85 ]──▶ data_field:uuid
   ```
2. **Host 2 (`account.acme-demo.test`) — Account Recovery Endpoint:**
   A separate lane captures `POST account.acme-demo.test/api/account/recover/confirm` accepting `uuid` in the JSON body:
   ```text
   endpoint:POST account.acme-demo.test/api/account/recover/confirm
     ──[ ACCEPTS_PARAM {param: "uuid", location: "body"} · conf 0.90 ]──▶ data_field:uuid
   ```
3. **Automatic Chain Inference (`app/services/graph_infer.py`):**
   On rebuild, the inference engine joins both observed facts through `data_field:uuid` and derives four typed edges — each carrying its `rule` ID and `because` premise IDs:
   - `REQUIRES_PARAM` (`conf 0.50`) on `/api/account/recover/confirm`
   - `data_field:uuid` —[`SATISFIES_REQUIRED_PARAM {impact: bypasses_guessability}`, `conf 0.45`]→ `POST account.../recover/confirm`
   - `GET api.../lookup` —[`ENABLES_CROSS_HOST_CHAIN {from_host: api, to_host: account, via_field: uuid}`, `conf 0.41`, rule `satisfy_enables_step@1`]→ `POST account.../recover/confirm`
   - `POST account.../recover/confirm` —[`COMPLETES_ATTACK_CHAIN {technique: recovery_identifier_abuse, outcome: Account Takeover}`, `conf 0.40`]→ `outcome:account-takeover`
4. **Exploitation & Dual-Session Verification:**
   `combinator-hunter` queries `bb_graph_query`, picks up the dashed amber chain, tests it across isolated Attacker/Victim accounts via the Identity Subsystem, and hands verified HTTP pairs to `report-writer`.

![Hunt Graph connecting api.acme-demo.test profile lookup leaking user_uuid to account.acme-demo.test account takeover](../assets/hunt-graph.jpg)

---

## Payment Sandbox Cookie Flip (Business Logic)

Complex business-logic bugs rarely trigger generic scanners. In a live travel-booking target captured in the portal's Intelligence view:

- **Observation captured with raw curl + browser evidence:**
  On `PUT /prebookings/sessions/{sid}/user_input`, sending `Cookie: sandbox_payment=true` flipped `is_sandbox` bidirectionally (`false ↔ true`) even when the endpoint returned `400 Request body must not be empty` — proving the server mutated session state **before** validating the request body.
- **Discriminator verified cleanly:**
  `GET /payment_data` reflected the mutated `is_sandbox` flag, separating real orders from sandbox-routed payment flows.
- **Controlled escalation (zero accidental live charge):**
  Because weaponizing the final `POST /payments/v1/paylib/order/{id}/payment` step risked triggering a real reservation or card charge, the agent logged the exact evidence file (`evidence/pricing/reprice_discriminator.md`), kept it as a high-signal **Observation** rather than an unverified claim, and routed the weaponization decision to the **Operator Inbox** (`bb_ask_operator`).

![Intelligence tab showing live business-logic observation for is_sandbox cookie flip alongside wildcard perimeter map and re-pricing probe](../assets/ui/intelligence.webp)

---

## Confirmed Findings Portfolio in Production

Real vulnerability classes discovered, verified with reproducible proof, and tracked inside the **BB-Huge Pro** portal (`33` findings tracked: `2` Critical, `8` High, `13` Confirmed):

| Vulnerability Class | CWE / CVSS | Proof & Verification Pattern |
|---|---|---|
| **Authenticated SQL Injection** | `CWE-89` · **CVSS 8.8 (High)** | Error-based + boolean-blind extraction on `accountId` statement parameter, confirmed & tagged |
| **Unauthenticated CMS File Write** | `CWE-306` · **CVSS 8.2 (High)** | Canary-proven & readback-proven write to `/api/cms/generic/v1/files/{sourceIdentifier}/{transactionId}` |
| **OAuth Redirect URI Theft + Session Fixation** | `CWE-601` / `CWE-384` · **Medium** | Zero-click victim code issuance & authorization code interception proven across two isolated accounts |
| **API Auth Bypass via Anonymously-Minted JWT** | **High** | Confirmed and reported e-commerce API authentication bypass |
| **Route Path Traversal Exposing Secrets** | **Medium** | Confirmed traversal on theme-assets route leaking `secrets.stencil.json` |
| **Subdomain Takeover (Dangling Unbounce)** | **Medium** | Confirmed content spoofing on trusted subdomain via unclaimed delegation |

![Findings Registry showing confirmed SQLi, OAuth Session Fixation, Unauthenticated File Write, and Information Disclosure findings](../assets/ui/findings.webp)

---

## 70-Minute Multi-Agent Hunt Cadence

How the 24-stage recon engine and the Agent Harness work together from minute 0 to a confirmed PoC:

![70-minute multi-agent hunting cadence: OP_AUTO_RECON, js-recon-hunter, api-subagent, hunter swarm, dual-session evaluation, confirmed PoC](../assets/bb-huge-cadence.gif)

| Window | Owner | Concrete output |
|---|---|---|
| `00–20m` | **24-stage Recon Engine** | Maps wildcard hosts, probes liveness, ranks target leads (zero AI tokens) |
| `20–30m` | **`js-recon-hunter`** | Mines JS bundles (`jsluice`/`js_deep`), uncovers `/v2/api-docs` Swagger spec |
| `30–40m` | **API Specialist** | Loads `swagger-analyzer` skill on demand, maps undocumented endpoints & parameters |
| `40–50m` | **`access-control-hunter` + `injection-hunter`** | Runs bounded probes in parallel with portal claims preventing duplicate testing |
| `50–60m` | **`vulnerability-evaluator` + `validator`** | Executes dual-session verification (SOP-2) + 3-perspective confirmation poll |
| `60–70m` | **`bb-fixer` + `report-writer`** | Writes runnable PoC script (`poc_<id>.py`) and platform-formatted report for human sign-off |

[Next: Knowledge Graph & Chain Inference :material-arrow-right:](knowledge-graph.md){ .md-button .md-button--primary }
