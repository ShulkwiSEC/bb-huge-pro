# Playbook: full-web-assessment

**Goal:** systematically hunt a ranked surface across vuln classes, tool-first, logging every
signal. **Owner:** lead dispatching vuln-class hunters (≤3 parallel per orchestration.md).

## Preconditions
- Ranked surface from **new-target-triage**. If the surface is authenticated, run **authz-sweep**
  and ensure an active session exists (dispatch `identity-manager` first).

## Dispatch map (route surface → specialist)
| Surface signal | Specialist |
|---|---|
| reflected/stored input, DOM sinks | `xss-hunter` |
| params to DB/shell/template/XML | `injection-hunter` |
| ID-bearing / role-gated endpoints | `access-control-hunter` (needs 2 identities) |
| URL/host-taking features (webhook, fetch, import) | `ssrf-hunter` |
| state-changing forms, `Access-Control-*`, framable actions | `csrf-cors-clickjacking-hunter` |
| upload/import/avatar, path/file params | `file-upload-traversal-hunter` |
| CDN/proxy-fronted, cacheable | `smuggling-cache-hunter` |
| `/api/`,`/v1/`, Swagger | `api-security-hunter` |
| `/graphql` | `graphql-hunter` |
| checkout/quota/redemption | `business-logic-hunter` → `race-condition-hunter` |

## Rules
- Each hunter is tool-first: run the class tools from `../tool-arsenal.md`, then manually verify and
  prove impact. Scanner output is a lead, never a finding.
- ≤3 parallel workers, only for independent surfaces/falsifiable branches. One item = one owner.
- Every confirmed primitive → `bb_log_observation`/`bb_log_hypothesis`, evidence handoff to lead.

## Aggregation
Lead reviews each handoff against policy + stored evidence, merges by proof. Confirmed primitives go
to **confirm-and-report**; leads-only (open redirect, DNS-only SSRF, introspection) go to
`chain-builder` for escalation.

## Stop conditions
- A cluster returns 3 consecutive KILLs → move to the next surface.
- Critical confirmed (RCE, ATO, mass PII) → escalate to **confirm-and-report** immediately.
