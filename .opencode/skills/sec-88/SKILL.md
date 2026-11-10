---
name: sec-88
description: Sec-88 bug-bounty knowledge base — feature-by-feature abuse checklists, per-industry web checklists, and platform playbooks for web, API, GraphQL, mobile (Android/iOS), cloud, network, Windows/Linux and LLM targets. Use when the task is choosing what to test next on a feature, walking a complete checklist for a bug class (2FA, file upload, password reset, payments, webhooks, IDOR, SSRF, cache poisoning, CORS, XSS, OAuth/SAML/JWT, GraphQL, race conditions), or needing the concrete test matrix for a program's industry (fintech, SaaS, e-commerce, healthcare, telecom). Triggers include checklist, methodology, feature abuse, what to test, test matrix, industry checklist, bug class coverage, pre-hunt plan.
---

# sec-88

A vendored bug-bounty knowledge base: the checklists and per-feature abuse
matrices from `sallam.gitbook.io/sec-88` (repo `h0tak88r/Sec-88`).

**What it is not:** not payloads, not tool docs, not a replacement for the
class skill. It answers *what have I not tested yet* on a given feature or
industry. Payloads live in the class skill and in `.opencode/rules/payloads.md`.

**Provenance:** `memory/kb/sec-88/` (verbatim copy, `manifest.json` has the
commit). Regenerate with `scripts/ingest_corpus.py https://github.com/h0tak88r/Sec-88 --name sec-88`.

## Load protocol

1. Read `memory/kb/sec-88/INDEX.md` for the section that matches the target.
2. Pick 1-3 notes; do **not** read a whole directory.
3. Turn the note's `- [ ]` items into the lane's test list, in order.

Never read the corpus into a report. It is input to test design; evidence still
comes from live requests against the in-scope target.

## Route table

| Target / task | Note |
|---|---|
| Web bug class coverage (cache, CORS, CSRF, SSRF, XSS, IDOR, open redirect, host header, desync) | `methodologies-checklists/web-bug-based-checklist.md` |
| Feature-by-feature abuse — 2FA, ban, captcha, comments, contact form, file upload, invites, messaging, money/paywall, newsletter, email/name/phone change, password change/reset, registration, reviews, rich text, social sharing, addresses, webhooks, API keys | `web-appsec/features-abuse/` |
| Service / tech-stack checklist (WordPress, Jenkins, Jira, Exchange, SAP, …) | `methodologies-checklists/web-services-based-checklist.md` |
| Industry-shaped scope (fintech, SaaS, e-comm, gov, healthcare, telecom) | `methodologies-checklists/industry-based-web-checklist.md` |
| Hunting methodology, scope triage, batching for big scopes | `methodologies-checklists/hunting-methodology.md` |
| Recon — subdomains, dorking, fingerprinting, big-scope orgs | `web-appsec/reconnaissance/` |
| API + GraphQL (BOLA, token attacks, mass assignment, excessive data, DoS) | `api-sec/`, `api-sec/graphql-api-security-testing/` |
| Auth — JWT, SAML, OAuth/OIDC misconfig, custom SSO, 403 bypass | `web-appsec/improper-authentication/`, `web-appsec/oauth-misconfigurations/`, `web-appsec/broken-access-control/403-bypass.md` |
| Mobile — APK/IPA, Frida, deep links, intents, content providers, SSL pinning, smali | `android-appsec/`, `ios-appsec/` |
| Cloud — Cognito, Firebase, S3, Salesforce | `cloud-sec/` |
| Network / infra — AD, Kerberos, pivoting, Linux & Windows privesc | `network-sec/`, `operating-systems/` |
| LLM / MCP / agentic surfaces | `ai-security/` |
| Source-to-exploit quick reference for a specific CVE or language | `programming/` |
| Disclosed write-ups for shape-of-bug inspiration | `write-ups/` |

## Use with the class skill

`sec-88` gives breadth (did I miss a feature?); the class skill gives depth
(how to actually break it). Route with `scripts/skill_route.py "<task>"`, take
the class skill it names, and use this corpus to build the checklist the class
skill does not enumerate.

Program rules override everything here: if the program forbids a technique, the
checklist item is skipped, not downgraded.
