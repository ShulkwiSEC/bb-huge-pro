---
title: "23 — Roster, brief tooling, and new hunting agents (2026-11-03)"
tags:
  - Harness
  - Multi-Agent
  - Tooling
---

# 23 — Roster, brief tooling, and new hunting agents (2026-11-03)

Built from the Ezviz hunt retro (`22-hunt-retro-ezviz-2026-11-03.md`).
Three parts: new hunting roles, a brief generator so no lane silently skips
the harness rules, and mechanical checks so those rules survive a cheap
model.

## 1. Three new hunting roles

Contracts (long form, house style):
`.opencode/oh-my-opencode-slim/{contract-miner,oauth-session-auditor,diff-hunter}.md`

| Role | Owns | Why it exists |
|---|---|---|
| `contract-miner` | the exact client-side request contract of one endpoint (fields, order, headers, auth mode, CSRF, encoding, success/error shape) | blind parameter guessing was the single largest waste in the Ezviz run — 23 requests vs 1 decisive one |
| `oauth-session-auditor` | authorization-server internals + session lifecycle (redirect_uri/state/PKCE/code binding/redemption, rotation at login, fixation, revocation, cookie scope) | both Ezviz Mediums lived here; generic API hunters skip this family |
| `diff-hunter` | fix drift between deployments of the same app (auth middleware, error verbosity, flags, CORS/headers, WAF rules, cookie flags, debug tooling, rate limits) | the regional mall twin was found but never mined for drift |

Registration (all three, deliberately, because the runtime reads more than one
source):
- `.opencode/opencode.json` → `agent` map (native project agents — the lever
  that actually makes a name dispatchable)
- `.opencode/oh-my-opencode-slim.json` → `agents` map (the documented roster
  mirror)
- `.opencode/coordinators.json` → `coordinators` list (the advisory roster)

## 2. How to dispatch a new role — and the two traps

**Trap 1 — the registry is not one file.** The runtime roster comes from the
installed `oh-my-opencode-slim` plugin, *not* only from
`.opencode/oh-my-opencode-slim.json`. A name that exists only in that JSON
may not dispatch; a name defined in `.opencode/opencode.json` (native project
agent) dispatches immediately. Verified empirically on 2026-11-03:
`contract-miner` (new, native) dispatched on the first try, while a
plugin-provided `fixer` kept its stale binding.

**Trap 2 — model bindings rot.** Two live examples:
- `explorer` / `fixer` were bound to `opencode-go/deepseek-v4-flash`; the live
  catalogue has `deepseek-v4.1-flash` → dispatch failed with "Model … is not
  available".
- `opencode-go/*` models also fail with "This Go model requires Global
  regions" in this workspace. The `opencode/*` (Zen) provider works.

Mitigations now in place:
- `.opencode/roster-models.snapshot.json` — captured model catalogue.
- `.opencode/roster-advisory.json` — coordinator/prompt names that are not
  dispatchable (30 of them), each with the reason and the operator decision
  still open (register or delete the file).
- `scripts/check_roster.py` — turns all of the above into one command.

## 3. Brief generator (replaces hand-written dispatch prompts)

`scripts/make_brief.py` builds a **ten-section** brief from the program
workspace + the repo rules:

ROLE · MISSION · SCOPE & POLICY · **TOOL POLICY** · KNOWN EVIDENCE · RULES
THAT MUST NOT BE SKIPPED · BUDGET & ORACLE · DO NOT REDO · DELIVERABLE
CONTRACT · STATE RULES

The two middle sections are the point: every lane receives the live
`## TOOL POLICY` verdict table generated from the program's own rules by
`scripts/tool_policy.py` (and enforced at run time by `scripts/toolrun.py`),
plus the media doctrine, the published-output rule, the
one-variable-per-request oracle discipline, the own-accounts rule, the
no-scanner rule, and the honesty rules — instead of the lead remembering to
paste them. If the policy engine cannot be evaluated, the section fails
closed: active classes DENY, passive at 1 rps.

```
scripts/make_brief.py --program ezviz --agent contract-miner \
  --task "recover the upload endpoint contract" --budget 8 \
  --scope fs.ezvizlife.com --evidence evidence/wave2-upload/SUMMARY.md \
  --out /tmp/brief.md
```

## 4. Mechanical preflight (the rules a cheap model skips)

`scripts/check_report_preflight.py` checks a report file for: exactly one
image embed that actually resolves (200 + `image/*`), zero internal paths or
harness IDs **in the submitted body** (hits inside HTML comments — the
operator-facing attachment manifest — are reported as INFO, because that block
is never submitted), self-containment of the body, an explicit severity
**claim** that must agree with the title (flip-condition and program-class
prose that names other severities is INFO by design — the rules require those
flip conditions), an explicit "not demonstrated" statement, and a title within
the platform limit. The first version of the severity check flagged flip
conditions as contradictions, i.e. it fought our own honesty rule — fixed on
2026-11-03 after the validation run.

`scripts/check_roster.py` checks the roster itself (model resolution,
coordinator dispatchability, orphan prompt files, native project agents).

## 5. What the lead still does by hand

- Decide the hunt surface and rank hypotheses (the judgment part).
- Choose the role per lane, and write the *oracle* and *stop conditions* —
  the generator carries the rules, not the thinking.
- Run the preflight before any package goes to the operator; a FAIL is a
  blocker, not a warning.

## 6. Open decisions for the operator

1. The 30 advisory-only names (`recon-agent`, `js-recon-hunter`,
   `exposure-hunter`, `identity-manager`, `oauth-sso-hunter`, `bb-librarian`,
   `bb-explorer`, `bb-fixer`, `bb-oracle`, …) — register them (they have
   contracts) or delete the prompt files. They are the trap that cost turns
   during the Ezviz hunt.
2. Whether the plugin roster should be pinned/versioned so a plugin update
   cannot silently re-break model bindings mid-engagement.
3. Whether `contracts` for the remaining proposed roles
   (`privilege-ladder`, `stateful-flow-fuzzer`, `replay-window`,
   `error-oracle-miner`, `dup-scout`, `triager-simon`, `evidence-composer`,
   `mobile-pairing-agent`) are worth building next.
