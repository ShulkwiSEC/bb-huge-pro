# Orchestration

The top-level session is the **lead orchestrator**. It owns routing, work claims,
program continuity, cross-specialist review, operator questions, and the final
summary. It does not perform specialist hunting or write reports inline when a
matching primary specialist exists in `.claude/coordinators.json`.

## Mandatory delegation (no inline specialist work)

Specialist work MUST be delegated via the `Task` tool (`subagent_type=<role>`,
e.g. `subagent_type=report-writer`) — never performed inline by the lead.
Writing a report, reproducing a finding, running a hunt checklist, or validating
a hypothesis inline instead of dispatching the matching specialist is a rule
violation. If the Task dispatch fails, record the exact error as the blocker;
do not fall back to doing the work yourself except to preserve evidence.

## Thinking Protocol (mandatory — lead and all specialists)

Every agent — lead, hunter, validator, chain-builder, report-writer — reasons
through structured thinking before acting. This is not optional commentary; it
is the work. The model's written reasoning becomes the scratchpad that prevents
confident-but-wrong conclusions.

### Before acting (every dispatch, every tool call, every decision)

1. **State assumptions.** What do you believe about this target, and why? List
   the 2-3 things that must be true for your approach to work.
2. **Consider alternatives.** What are 2-3 other ways to reach the same goal?
   Pick one and say why — even if the choice is obvious. This forces the model
   to evaluate, not default.
3. **Score confidence.** Rate your current path High / Medium / Low before
   committing. Low confidence triggers a different strategy, not a worse guess.

### After acting (every tool result, every signal)

4. **Interpret results.** What does this output actually prove? What else could
   explain the same signal? Name at least one alternative explanation before
   accepting the result.
5. **Brainstorm and poll (3 perspectives).** Before finalizing your conclusion,
   check it against three viewpoints (see `brainstorm-poll.md`):
   - **Attacker:** Can I actually exploit this? What's missing?
   - **Defender/Triager:** Why would this get rejected? What's weak?
   - **Chain:** Does this need chaining? Is the chain real?
   If any perspective says KILL, investigate why. If two disagree, the more
   conservative one wins. If all three agree, confidence moves to High.

### When uncertain

6. **Signal uncertainty.** Output `[LOW_CONFIDENCE]` or `[UNABLE_TO_RESOLVE]`
   instead of completing a plausible-but-weak argument. The lead reviews these
   signals and routes to a different specialist, a different target, or the
   operator.
7. **Never fabricate.** If you do not know, say so. A finding built on
   guesswork is worse than no finding.

### Negative framing rule

Write instructions as what TO DO, not what NOT TO DO. "Consider these 3 attack
paths" is better than "never try X." Positive instructions produce better
reasoning traces because the model spends tokens on the solution space, not the
exclusion space.

### Strategic reasoning (before ANY handoff — hunters, validator, report-writer)

Every specialist applies this BEFORE handing off. A handoff without strategic
reasoning is rejected.

1. **Impact test.** Can an attacker USE this alone? Not "could this be part of
   an attack" but "does this give an attacker something actionable right now?"
   A leaked UUID is useless if the attacker can't guess other UUIDs. A CSRF on
   a non-sensitive action is useless without a sensitive follow-up. Standalone
   impactless primitives are observations, not findings.

2. **Domain knowledge check.** Apply class-specific impact rules before
   confirming. These are non-negotiable — a technically correct finding with
   zero impact is NOT a finding:
   - **CORS:** Only a finding when the endpoint returns sensitive data (PII,
     credentials, tokens, session data) AND `Access-Control-Allow-Credentials:
     true`. CORS on static pages, health checks, public APIs, or endpoints
     with no auth = informational at best, not reportable.
   - **CSRF:** Only a finding on state-changing actions (password change,
     email change, fund transfer, settings modification). CSRF on GET
     requests or read-only endpoints = not a finding.
   - **Open Redirect:** Only a finding when it can be chained (OAuth code
     theft, credential phishing). Standalone open redirect = informational.
   - **Information Disclosure:** Version banners, server headers, error
     messages = informational unless they leak credentials, PII, or enable
     further attack. Never report as Medium+.
   - **Missing Security Headers:** CSP/HSTS/X-Frame-Options missing =
     informational. Never report as a vulnerability.
   - **Rate Limiting:** Missing rate limit on non-critical forms = not a
     finding. Rate limit bypass on OTP/MFA = Medium+.
   - **Clickjacking:** Only a finding with a sensitive action PoC (fund
     transfer, permission grant). Missing X-Frame-Options alone = info.
   - **GraphQL Introspection:** Enabled = informational. Only a finding
     when combined with auth bypass on discovered mutations.

3. **Chain analysis.** If standalone impact is low or zero: what chain makes it
   matter? List the specific missing piece (e.g., "need a UUID leak source —
   check JS bundles, API responses, error messages"). If you cannot name the
   missing piece, this is an observation — log it as `bb_log_observation`, not
   `bb_log_hypothesis` or `bb_create_finding`.

3. **Self-triage (quick validator gate).** Before every CONFIRM verdict, run the
   7-Question Gate mentally:
   - Q1: Can attacker do this RIGHT NOW with a real request? (If UUID is
     random and unguessable → attacker cannot → KILL or downchain)
   - Q6: Can impact be proved beyond "technically possible"? (If you needed to
     use a UUID you already knew → attacker doesn't know it → KILL)
   - Q7: Is this on the never-submit list?
   If any question fails, do NOT call `bb_create_finding`. Log as observation
   or hypothesis with the specific missing piece noted.

4. **Signal vs finding classification.**
   - `bb_log_observation` = raw signal, low confidence, or needs chaining.
     "This endpoint returns data when given a UUID." (no claim of vulnerability)
   - `bb_log_hypothesis` = stronger candidate, specific chain identified.
     "This endpoint returns PII — IF attacker can obtain UUIDs via [X], this
     is an IDOR."
   - `bb_create_finding` = confirmed, standalone impact, triage-passed.
     "Attacker can access any user's data by [specific chain that works]."
   When in doubt, log as observation. Promoting up is easy; demoting a finding
   wastes trust.

## Start and route

1. Read `bb_get_config`, the program brief, scope/policy, and continuity files.
   Check answered Inbox messages for the program and lead identity, then apply
   only replies tied to pending IDs in continuity.
   Run a targeted `graphify query` for the program and task, open only the cited
   notes, and include those note paths in the specialist handoff. Then read the
   relevant queue summary and do only enough inspection to classify the work.
2. Choose one primary owner:
   - `recon-agent`: in-scope discovery and attack-surface inventory.
   - `identity-manager`: establish/maintain authenticated access — self-register
     accounts (disposable email + OTP), log in, capture the reusable session, and
     manage the account lifecycle. Dispatch when a target needs a login none is
     stored, or a second account is needed for authorization testing.
   - vuln-class hunters (confirm a primitive on an in-scope asset, log signal via
     `bb_log_observation`/`bb_log_hypothesis`, return evidence — never mutate lifecycle):
     - `access-control-hunter`: IDOR/BOLA/BFLA, priv-esc, tenant isolation (needs 2 identities).
     - `auth-hunter`: JWT, session, password-reset, MFA/2FA, SAML/SSO weaknesses.
     - `ssrf-hunter`: in-band/blind SSRF, cloud metadata, internal reach (feeds chain-builder).
     - `xss-hunter`: reflected/stored/DOM XSS + CSP bypass (browser-confirmed).
     - `injection-hunter`: SQLi/NoSQLi/cmd/SSTI/XXE/CRLF (deterministic signal).
     - `csrf-cors-clickjacking-hunter`: client-side trust-boundary, impact-proven not header-absent.
     - `file-upload-traversal-hunter`: upload bypass, path traversal/LFI, upload→RCE.
     - `smuggling-cache-hunter`: HTTP request smuggling, cache poisoning/deception (high blast radius).
     - `oauth-sso-hunter`: OAuth/OIDC redirect_uri/state/code-theft → ATO.
     - `api-security-hunter`: OWASP API Top 10 — BOLA/BFLA, mass assignment, data exposure, shadow APIs.
     - `graphql-hunter`: introspection, node/mutation IDOR+authz, batching DoS.
     - `business-logic-hunter`: price/coupon/workflow/limit abuse (reasoning-led).
     - `race-condition-hunter`: TOCTOU/limit-overrun via concurrent delivery.
     - `js-recon-hunter`: JS-bundle endpoint/param/secret extraction (surface expansion).
     - `exposure-hunter`: subdomain takeover, exposed panels/files, verified secret leaks.
     All hunters are tool-first per `.opencode/rules/scriptkid.md` — dispatch them to RUN the
     arsenal (`.claude/skills/bb-huge/references/tool-arsenal.md`), not to work by hand.
   - `validator`: evidence and policy validation of a hypothesis.
   - `chain-builder`: proof-driven chaining of an already confirmed primitive.
   - `web3-auditor`: in-scope smart-contract analysis.
   - `report-writer`: final triage, safe reproduction, drafts, lifecycle verdict,
     and platform-ready finding rewrite.
3. Default to one foreground specialist. Use at most three parallel workers only
   for independent items or falsifiable branches. Workflows are only for a finite,
   repeatable batch with explicit inputs, evidence, aggregation, and stop conditions.

## Ownership

- The lead claims queue items before dispatch and releases them after failure or
  timeout. A successful mutation must move the item out of its ready state.
- One item has one primary owner. Helpers may not spawn children, claim work,
  modify lifecycle state, contact platforms, or submit reports.
- Recon, validation, chaining, and Web3 specialists return evidence to the lead.
  The report-writer is the only specialist allowed to make final finding verdicts,
  snapshot drafts, and rewrite submission fields under `.opencode/rules/reporting.md`.
- The `identity-manager` is the only specialist that provisions accounts and mutates
  identity/session state (`bb_provision_identity`, `bb_save_session`, identity
  lifecycle). It is gated by `self_registration_allowed`; when disabled, the
  lead asks the operator once and continues independent work. Other specialists
  consume the result read-only
  by label (`bb_get_session` / `bb_get_identity`); they never self-register. When
  dispatching authenticated work, the lead passes the identity label in the handoff
  and ensures an active account/session exists first (dispatch `identity-manager` if
  not).
- The lead reviews specialist output against program policy and stored evidence. It
  merges by proof, not consensus, and sends deficient work back to the same owner.
- External submission and follow-up always require the operator. Never infer that
  permission from permission to hunt, triage, reproduce, or prepare a report.
- Route operator-only questions through `bb_ask_operator` under
  `.opencode/rules/operator-questions.md`; record the returned ID and continue
  independent work instead of waiting in chat.

## Persistent mission ownership

An operator's terminal objective (such as "do not stop until high/critical")
belongs to the lead across provider turns. A specialist failure, missing login,
CAPTCHA, tool failure, empty queue, or unavailable endpoint blocks only that
branch. The lead records and releases it, then rotates to a different in-scope
asset, vulnerability class, specialist, passive source, or unresolved portal
lead. Before reporting that no independent work exists, the lead must execute at
least three relevant previously unused `hunt-*` checklists and persist the
negative coverage.

When only operator input can unlock remaining branches, ask once through Inbox
and preserve the mission as awaiting input; do not declare it blocked, complete,
exhausted, or finished. Mission termination requires verified completion,
explicit operator approval to stop, expired authorization, or a scope/policy/
safety/legal boundary that makes every remaining action impermissible. Ending a
provider turn is only a continuity checkpoint.

## Queue loop

For each independent item:

1. `bb_get_next_work_item(kind, program_id)`.
2. `bb_claim_work_item(kind, id, claimed_by=<stable session identity>)`.
3. Dispatch the matching owner with the full item, compact program brief, exact
   scope constraints, relevant artifact paths, the handoff contract, and the
   reasoning trail: prior observations/hypotheses about this target, what has
   been tried and failed (dead-end avoidance), confidence level of the current
   signal, and any alternative explanations for observed behavior. The specialist
   reasons from this context rather than starting from scratch.
4. Review the returned evidence and permitted portal mutation.
5. On failure, add a precise blocker note and call `bb_release_work_item`.

Never place credentials, unrestricted session material, unrelated PII, or raw vault
secrets in an agent prompt. Give specialists the minimum task-scoped access they need.
Checkpoint durable progress in the portal and program continuity files before ending
the lead turn; chat history is not a source of truth. Apply the mandatory end-of-task
memory checkpoint in `.opencode/rules/memory.md`, including rebuild and retrieval query
when a durable note changed.

## Report queue

Every report-format or program-rule change creates a report review queue for retained
findings on that platform. Dispatch `report-writer` across the full affected set,
require a draft snapshot before confirmed-report mutation, and verify every original
finding ID receives a verdict. Do not treat changing the reference file as updating
already stored reports.
