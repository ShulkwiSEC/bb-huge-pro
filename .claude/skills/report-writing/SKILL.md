---
name: report-writing
description: Bug bounty report writing — modular skill with platform-specific sub-skills. Load this skill for the routing table, then load the platform-specific sub-skill for the target. Validation gates and the submittability/always-rejected decision are owned by triage-validation; this skill owns the written report itself. Never use "could potentially" — prove it or don't report.
sources: community, operator_experience
---

# REPORT WRITING — Router

Impact-first. Human tone. No theoretical language. Triagers are people.

## NON-NEGOTIABLE RULES (always load)

1. **Never use "could potentially", "may allow", or "could be used to".** Either it does the thing or it doesn't.
2. **Every report MUST open with Feature Context** — what the feature does, who uses it, what data it handles, auth state. No exceptions.
3. **Title formula:** `[Bug Class] in [Exact Endpoint] allows [attacker role] to [impact]`
4. **PoC is mandatory** — runnable script + real output, not just HTTP captures or a `.http` file.
5. **Two test accounts minimum** — attacker + victim. One account testing itself is not a finding.

## LOADING STRATEGY

Load in this order:
1. **This file** (router) — always loaded
2. **`core/rules.md`** — title formula, Feature Context, anti-rejection patterns
3. **Platform sub-skill** — load ONLY the one matching the target:

| Platform | Load | Notes |
|---|---|---|
| HackerOne | `platforms/hackerone.md` | Narrative tone, CVSS 3.1, triager-set severity |
| Bugcrowd | `platforms/bugcrowd.md` | Structured, VRT category, severity-request paragraph |
| Intigriti | `platforms/intigriti.md` | Between narrative/structured, PoC video valued |
| Immunefi | `platforms/immunefi.md` | PoC-first, Foundry/Hardhat code is deliverable |
| Bugbounty.sa | `platforms/bugbountysa.md` | HTML via bbsa CLI, no raw Markdown |
| YesWeHack | `platforms/yeswehack.md` | Similar to Intigriti |

4. **Reference cards** (only when needed):
   - `reference/cvss.md` — when scoring is required
   - `reference/severity.md` — when deciding severity level
   - `core/tone.md` — when escalation language is needed
   - `core/checklist.md` — always load before finalizing

## CHAINS

- **`triage-validation`** — load BEFORE this skill. Never write up a finding that fails the 7-Question Gate.
- **`evidence-hygiene`** — load when attaching screenshots/HARs. Redact cookies + PII before attachment.
- **`redteam-report-template`** — swap this skill entirely if engagement is external red team (not bug bounty).
- **`bb-methodology`** — Phase 5 calls `/report` which loads this skill for platform-specific template.

## WHAT TRIAGERS ACTUALLY READ

1. **Title** (3 seconds)
2. **First paragraph** (15 seconds) — Feature Context + impact
3. **HTTP request block** (30 seconds) — copy-pasteable curl
4. **Reproduction steps** — only if first three convinced
5. **Everything else** — only on follow-up

Optimize the top. Save narrative for the middle.
