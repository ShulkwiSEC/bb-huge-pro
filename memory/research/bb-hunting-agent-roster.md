---
title: Bug-bounty / web hunting agent roster — research & build plan
type: research
status: proposal (awaiting operator sign-off before authoring)
date: 2026-09-11
---

# Bug-bounty / web specialist agent roster — research catalog & build plan

Deep-research output for the request: *"we lack cybersec / bug-bounty hunting agents
on all 3 providers (opencode, opencode, opencode) — deep-research and collect a lot of
specialist agents and workflows for bug bounty and web."*

Scope confirmed with operator: **core web vuln classes + auth & API + business-logic /
recon-depth**. NOT mobile/binary/source-code/AI. Method: **both** direct-download
(license-permitting) **and** hand-write. **Plus** a multi-agent playbook/workflow layer.

Related: [[orchestration]] · [[system_build_agents]] · current agents live in
`.opencode/agents/`, `.opencode/agents/` (+ `.opencode/native-agents/*.toml`), `.opencode/agents/`.

---

## 1. The gap (why this is needed)

All 3 harnesses carry the **same 11 agents**. Of those, only **6 are hunting**
coordinators and every one is a *lifecycle-stage* role, not a vuln-class specialist:

| Current hunting agent | Role |
|---|---|
| recon-agent | subdomain/host discovery |
| identity-manager | account/session provisioning |
| validator | 7-Question Gate triage |
| chain-builder | exploit chaining |
| web3-auditor | smart contracts |
| report-writer | triage → submission-ready report |

There is **no per-vuln-class web hunting specialist** (no XSS, injection, IDOR/authz,
auth/JWT/OAuth, SSRF, API, business-logic, upload/traversal, smuggling/cache…), even
though `.opencode/skills/` holds 350+ vuln-class skill docs that no agent currently owns.
The lead orchestrator has recon/validate/chain/report but nothing to *route the actual
hunting to*.

---

## 2. Sources found (deep research)

| Repo | What it is | Web-relevant content | License | Use |
|---|---|---|---|---|
| **H-mmer/pentest-agents** | Multi-harness bug-bounty framework (opencode Code, opencode, Gemini, …). 50 agents, 26 cmds, MCP servers, hunt loops. 916★ | 19 "H1 weakness specialists": xss/sqli/csrf/ssrf/ssti/idor/auth/rce/xxe/file-upload/cors/open-redirect/subdomain-takeover/business-logic/race-condition/privesc/oauth/info-disclosure/llm; + graphql-audit, js-analyzer, waf-profiler, poc-builder, scope-check, dast-devils-advocate, correlator | **NONE** (`license:null`; "authorized use only") | **Blueprint only** — do NOT copy verbatim; mirror the roster + design in our own words |
| **0xSteph/pentest-ai-agents** | 50 opencode Code subagents, offensive security | Web Hunter, API Security, Business Logic Hunter, Bug Bounty Hunter, Exploit Guide, Code Auditor, Crypto Analyzer | **MIT** | **Direct download OK** (adapt to our contract) |
| **Gabson0x/bountyforge** | Parallel bug-bounty skill, web/API + contracts, H1/Bugcrowd/Intigriti/Immunefi reports, 4-gate (Refutation→Reachability→Trigger→Impact) | Web/API, Access Control, Business Logic, Recon agents; platform report templates | **NONE stated** | Blueprint only (esp. the 4-gate + platform report mapping) |
| **VoltAgent/awesome-opencode-subagents** | 100+ general subagents incl. `04-quality-security/penetration-tester.md` | penetration-tester, security-auditor templates | **MIT** | Direct download OK (style reference) |
| **elementalsouls/opencode-BugHunter** | 82 skills, 24 vuln classes, 681 disclosed-report patterns | vuln-class skill content | check repo | Skills — we already have skills; mine for report patterns only |
| **Eyadkelleh/awesome-skills-security** | SecLists-as-skills + `bug-bounty-hunter.md` agent | wordlists/payloads + 1 agent | check repo | Payload/wordlist reference |

**Net licensing rule:** only MIT sources (0xSteph, VoltAgent) may be copied verbatim.
Everything must be **adapted** anyway because bb-huge agents need our contract (bb_*
MCP tools, [[operator-questions]] inbox, scope.yaml guard, no-lifecycle-mutation rule,
handoff format). So the practical plan = **hand-write in our house style using these
repos as blueprints; lift MIT text where it saves effort.** This satisfies "do both."

---

## 3. Proposed new roster (15 hunting specialists)

House-style match (see `.opencode/agents/validator.md`, `chain-builder.md`): tight
frontmatter, scope/ownership reminder, decision tables/checklists, fixed output format,
returns evidence to lead — **never** mutates lifecycle (only report-writer does).
Each new agent gets a `## Skills to load` line pointing at the relevant `.opencode/skills/`
docs (reuse, don't restate) and lists the `bb_log_observation` / `bb_log_hypothesis`
tools it uses to hand signal back.

### A. Core web vuln classes (7)
1. **xss-hunter** — reflected/stored/DOM, CSP bypass, sink analysis. Skills: `xss-*`, `csp-bypass-advanced`. Blueprint: H-mmer xss-hunter.
2. **injection-hunter** — SQLi/NoSQLi/cmd-injection/SSTI/XXE/CRLF (one agent, sub-playbooks). Skills: `advanced-sql-injection-sqli`, `nosql-injection`, `cmdi-command-injection`, `server-side-template-injection`, `hunt-xxe`, `crlf-injection`. *Split into sqli+ssti+xxe later if too broad.*
3. **access-control-hunter** — IDOR/BOLA/BFLA, forced browsing, privilege escalation. Skills: `bola-idor`, `broken-object-level-authorization`, `access-control`, `authz-bypass`. Needs 2 identities (attacker/victim) from identity-manager.
4. **ssrf-hunter** — blind/in-band SSRF, cloud metadata (169.254.169.254). Skills: `aws-metadata-ssrf`, `aws-imdsv2-ssrf-bypass`. Hands confirmed primitive to chain-builder.
5. **csrf-cors-clickjacking-hunter** — client-side trust boundary. Skills: `csrf`, `cors-misconfiguration-exploitation`, `clickjacking-ui-redressing`. (validator's never-submit list applies — these usually need a chain.)
6. **file-upload-traversal-hunter** — upload bypass, path traversal/LFI, upload→RCE. Skills: `insecure-file-upload`, `path-traversal-lfi`, `arbitrary-write-to-rce`.
7. **smuggling-cache-hunter** — HTTP request smuggling, cache poisoning/deception. Skills: `request-smuggling`, `cache-deception`, `cspt`.

### B. Auth & API (4)
8. **auth-hunter** — JWT (alg confusion/null sig), session, password-reset, 2FA/MFA bypass, SAML. Skills: `jwt-*`, `2fa-bypass`, `password-reset-flaws`, `saml-sso-assertion-attacks`, `session-fixation`.
9. **oauth-sso-hunter** — OAuth/OIDC flows, redirect_uri, state, code/token theft. Skills: `oauth-flow-exploitation`, `oauth-state-parameter-abuse`. Pairs with open-redirect → chain-builder for ATO.
10. **api-security-hunter** — OWASP API Top 10, mass assignment, rate-limit, BFLA. Skills: `api-authorization-and-bola`, `api-mass-assignment-exploitation`, `api-rate-limit-bypass-techniques`.
11. **graphql-hunter** — introspection, batching, authz-on-mutations, DoS. Skills: `api-security`, GraphQL skills. Blueprint: H-mmer graphql-audit.

### C. Business logic & recon depth (4)
12. **business-logic-hunter** — price/quantity/coupon/workflow/state-machine abuse. Skills: `business-logic-*`. Blueprint: 0xSteph Business Logic Hunter (MIT).
13. **race-condition-hunter** — TOCTOU, limit-overrun, single-packet attack. Skills: `race-condition-toctou-exploitation`. *Could fold into #12.*
14. **js-recon-hunter** — JS bundle analysis, endpoint/secret extraction, source-map mining. Skills: `api-recon-and-docs`, recon playbook. Extends recon-agent; feeds new endpoints to the portal.
15. **exposure-hunter** — secret leaks, exposed panels/dashboards, subdomain takeover, sensitive info-disclosure. Skills: `insecure-source-code-management`, `subdomain-takeover`, `info-disclosure`.

*Optional supporting (defer unless wanted):* `poc-builder` (safe PoC scaffolding),
`dast-devils-advocate` (adversarial pre-report check — overlaps validator).

---

## 4. Multi-agent playbook / workflow layer

No harness has a `commands/` or `workflows/` dir today; orchestration is
`coordinators.json` + [[orchestration]]. **Portable design:** author playbooks as
lazy-loaded reference docs under `.opencode/skills/bb-huge/references/playbooks/*.md`
(mirrored to opencode/opencode skill trees) that the **lead orchestrator** loads and
executes by dispatching the specialists above. Each playbook = ordered stages, owner
per stage, parallel-branch rules, evidence aggregation, stop conditions. (Optional
per-harness slash-command wrappers later — opencode `.opencode/commands/`, opencode skills,
opencode commands — but the ref-doc is the source of truth so it stays DRY.)

Proposed playbooks:
- **new-target-triage** — recon-agent → js-recon-hunter → exposure-hunter → scope-check → ranked surface into portal.
- **full-web-assessment** — fan out (≤3 parallel per orchestration.md) the vuln-class hunters over ranked surface; each logs observations.
- **authz-sweep** — identity-manager (2 accounts) → access-control-hunter + auth-hunter + oauth-sso-hunter across authenticated surface.
- **api-assessment** — api-security-hunter + graphql-hunter + auth-hunter over discovered API/Swagger/GraphQL.
- **confirm-and-report** — validator → chain-builder (if CHAIN REQUIRED) → report-writer (platform-specific, operator gate). Reuses existing lifecycle agents.

---

## 5. Per-harness authoring recipe (per new agent)

Verified against current repo layout:

1. `.opencode/agents/<name>.md` — frontmatter `name / description / tools / memory: project` + body.
2. `.opencode/agents/<name>.md` — **identical** to the opencode file.
3. `.opencode/native-agents/<name>.toml` — thin pointer (`name`, `description`,
   `developer_instructions = "Read .opencode/agents/<name>.md and follow it…"`), like existing `validator.toml`.
4. `.opencode/agents/<name>.md` — same as opencode **minus the `tools:` line** (established repo convention).
5. Add `<name>` to all three `coordinators.json`.
6. Add routing rows to `.opencode/rules/orchestration.md` "Choose one primary owner" list (+ opencode/opencode `rules/` mirrors if they diverge).

**Open item to verify at build time:** the repo's `.opencode/agents/*.md` uses our own
`name/description/memory` frontmatter, but real OpenCode expects `.opencode/agent/`
(singular) with `mode:`/`tools:`-map frontmatter. Confirm whether the current
`.opencode/agents/` files are actually loaded by opencode or are a repo mirror before
mass-authoring — don't want 15 dead files. (Existing 11 already use this convention, so
matching it is at worst consistent-with-current.)

---

## 6. Recommended build order (after sign-off)

1. Author 3 pilot agents end-to-end across all 3 harnesses (**access-control-hunter,
   auth-hunter, ssrf-hunter** — highest payout classes) + wire coordinators/routing +
   one unittest asserting each harness file exists & parses. Verify opencode actually
   loads them.
2. On green, batch-author the remaining 12 with a small generator script (opencode md →
   opencode md + toml + opencode md) to keep the 4 files per agent in sync.
3. Author the 5 playbook reference docs + orchestration routing.
4. Update `bb-huge/SKILL.md` FIELD DISPATCH / SOP to mention the new specialists.
5. `memory/rebuild.sh` + targeted `graphify query` to confirm retrieval.

---

## 7. Open questions for operator

- **Roster size:** 15 hunting agents as above, or trim (e.g. fold race-condition into
  business-logic, drop csrf/cors into validator+chain-builder)? Default: build all 15.
- **injection-hunter:** one broad agent vs. split sqli / ssti / xxe / cmdi. Default: one, split later.
- **Generator script:** OK to add a small `scripts/gen-agent.py` that emits the 4 files
  per agent from one source, so future agents stay in sync? Default: yes.
- **Direct-download:** confirm we adapt (not commit verbatim) even MIT sources, so every
  agent speaks the bb-huge contract. Default: yes.
