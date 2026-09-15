# Playbook: confirm-and-report

**Goal:** take a hunter-confirmed primitive to a validated, chained-if-needed, submission-ready
report. **Owner:** lead dispatching the lifecycle specialists. Reuses existing agents.

## Preconditions
- A vuln-class hunter returned a CONFIRMED primitive with reproducible evidence (exact
  request/response, scope clause), logged via `bb_log_observation`/`bb_log_hypothesis`.

## Stages
1. **validator** — 7-Question Gate + 4 gates against exact program scope/policy. Verdict:
   `PASS` / `KILL Q#` / `DOWNGRADE` / `CHAIN REQUIRED`. Never-submit-list items (open redirect,
   DNS-only SSRF, bare CORS/clickjacking, self-XSS, introspection) are killed unless chained.
2. **chain-builder** — only if `CHAIN REQUIRED` or severity is liftable. Build and PROVE the chain
   end-to-end (e.g. open-redirect→OAuth code theft→ATO; SSRF→metadata→IAM; stored-XSS→admin).
3. **report-writer** — the ONLY agent that makes final verdicts and mutates finding lifecycle:
   snapshot with `bb_create_draft`, rewrite to the platform-specific format
   (`.opencode/rules/reporting.md` + the platform reference: bugbounty.sa / HackerOne / Intigriti),
   set `status=confirmed`. Fresh, safe reproduction from a clean state; redact secrets/PII.

## Rules
- Only report-writer changes lifecycle status or submission fields. Hunters/validator/chain-builder
  return evidence only.
- One root-cause vuln per report. PoC mandatory. No raw scanner output as the report body.
- **External submission and follow-up ALWAYS require the operator** — never inferred from permission
  to hunt. Route the ask via `bb_ask_operator`. bugbounty.sa submission is irreversible (operator pushes).

## Stop conditions
- validator KILL → record reason, back to hunting.
- validator DOWNGRADE → hunter reproduces with the missing evidence (e.g. victim PII), re-triage.
- Confirmed → draft prepared, `status=confirmed`, operator notified for the submission decision.
