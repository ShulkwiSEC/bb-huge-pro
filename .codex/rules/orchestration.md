# Orchestration

The top-level session is the **lead orchestrator**. It owns routing, work claims,
Current Work State, cross-specialist review, operator questions, and the final
summary. It does not perform specialist hunting or write reports inline when a
matching primary specialist exists in `.codex/coordinators.json`.

The lead selects every owner and worker itself from the routing map below.
The operator supplies objectives, scope, and approvals — never per-task agent
assignments. When the lead hesitates over which specialist fits, it decides by
vulnerability class and evidence needed, and routes to `hermes-glm` (the GLM
overflow worker) whenever no primary specialist matches or a branch has stalled.

## Mandatory delegation (no inline specialist work)

Specialist work MUST be delegated through Codex's native agent mechanism, using
the matching role from `.codex/agents/<role>.toml` — never performed inline by the lead.
Writing a report, reproducing a finding, running a hunt checklist, or validating
a hypothesis inline instead of dispatching the matching specialist is a rule
violation. If native Codex agent dispatch is unavailable or fails, record the exact error as the blocker;
do not fall back to doing the work yourself except to preserve evidence.

This mandate applies to live bounty work and findings entering the portal/report
lifecycle. A bounded synthetic fixture, local code-review benchmark, or harness
acceptance test may be completed inline when it cannot create or mutate a bounty
finding; do not dispatch a specialist solely to restate that local analysis.

## Execution cycle (mandatory — lead and all specialists)

Use one evidence-driven cycle for every meaningful branch. OODA supplies the
decision discipline; ReAct supplies the tool-feedback loop. Record concise
decisions and evidence, not private token-by-token reasoning.

1. **Observe / Thought:** read `PROGRESS.md`, the relevant Portal record,
   scope/policy, and newest tool result. State material facts and unknowns.
2. **Orient:** compare the observation with the objective and success criteria.
   Name assumptions and at least one plausible alternative explanation. Check
   for existing work before creating or dispatching anything.
3. **Decide:** choose one bounded action, expected evidence, primary owner, and
   confidence (High / Medium / Low). Low confidence selects a discriminating
   test or a different approach.
4. **Act:** execute the smallest safe tool call or delegated task. Treat the
   returned observation as input to a new cycle, not as proof by itself.
5. **Verify:** decide what the result proves and persist evidence + record
   mutations to the portal. When the next action or material state changes, update
   `PROGRESS.md` with the compact current state; do not log every request.

Do the full cycle before a new branch, dispatch, mutation, or verdict. Closely
related read-only calls may share one cycle. Never repeat an unchanged action
without new evidence; re-orient after a failed attempt.

### Capability and model routing

For a hunter task, load only the selected vulnerability skill and the compact
attacker-mindset reference at `.codex/skills/bb-methodology/core/mindset.md`.
Name the attacker outcome, form at most three target-specific hypotheses across
trust, state, or version boundaries, then run the cheapest test that separates
them. Tool output updates the hypotheses; a generic checklist is not a result.

When the expected proof is blind, delayed, stored for another viewer, or
otherwise asynchronous, load `.codex/skills/webhook-oob/SKILL.md` and provision
a program-scoped `bb_create_webhook` endpoint with a unique identifier before
browser debugging or repeated manual probes. This includes stored/admin-view
XSS and blind SSRF, XXE, command injection, and SSTI. Prefer the durable bb-huge
receiver; use an external collaborator only when the portal receiver is
unavailable or the required protocol is unsupported.

Route mechanical discovery, retrieval, polling, and extraction to an economical
model at medium effort. Route exploit verification to a capable model at medium
effort. Route chain construction, subtle state/business logic, race conditions,
and final validation to the strongest available model at high effort. Escalate
after a concrete uncertainty, not merely because one attempt failed. Provider
adapters map these classes to provider-specific model names.

### Before finalizing a signal or verdict

**Brainstorm and poll (3 perspectives).** Check the conclusion against three
viewpoints (see `brainstorm-poll.md`):
   - **Attacker:** Can I actually exploit this? What's missing?
   - **Defender/Triager:** Why would this get rejected? What's weak?
   - **Chain:** Does this need chaining? Is the chain real?
   If any perspective says KILL, investigate why. If two disagree, the more
   conservative one wins. If all three agree, confidence moves to High.

### When uncertain

1. **Signal uncertainty.** Output `[LOW_CONFIDENCE]` or `[UNABLE_TO_RESOLVE]`
   instead of completing a plausible-but-weak argument. The lead reviews these
   signals and routes to a different specialist, a different target, or the
   operator.
2. **Never fabricate.** If you do not know, say so. A finding built on
   guesswork is worse than no finding.

## Continuous mission loop

When the operator explicitly gives a terminal, long-running objective and the
provider exposes native Goal mode or a goal tool, start that goal immediately
with the operator's outcome as its completion criterion. In Codex, use `/goal`
in an interactive CLI/IDE session or `create_goal` when that tool is available.
The native goal owns turn continuation; `PROGRESS.md` owns recovery across
compaction, interruption, and later sessions.

At loop entry, read `PROGRESS.md` and reconcile it with current Portal records.
At meaningful state transitions and before compaction, handoff, or yield, replace
`PROGRESS.md` with the compact current work state. It contains the current objective,
completed work, decisions, open questions, blockers, next action, and critical
references—not a transcript or complete attempt history. The lead verifies worker
results against authoritative Portal records and integrates validated outcomes.

For an active terminal objective, repeat this bounded loop without waiting for
another prompt while safe, independent work remains:

```text
read Current Work State → select unclaimed work → claim → assemble bounded context
→ dispatch/act → verify → update Current Work State → renew or release claim → select next work
```

The loop is persistent, not infinite. Each iteration must change durable state,
produce new evidence, or eliminate a recorded branch. Two equivalent failures
trigger re-orientation; a third no-progress attempt closes that branch with a
dead-end record and rotates elsewhere. Provider turn, context, time, or budget
limits create a concise Current Work State update and fresh-session resume, not a
false success verdict.

Terminate only with one explicit state: `completed` (success criteria verified),
`awaiting_input` (all executable branches require recorded operator input),
`stopped` (operator request or authorization expiry), or `safety_stop` (every
remaining action violates scope, policy, safety, or law). Persist the state,
reason, evidence reference, active-claim disposition, and next action before
yielding. A prompt cannot override runtime limits or authorization gates.

### Negative framing rule

Write instructions as what TO DO, not what NOT TO DO. "Consider these 3 attack
paths" is better than "never try X." Positive instructions produce better
reasoning traces because the model spends tokens on the solution space, not the
exclusion space.

### Strategic reasoning (before ANY handoff — hunters, validator, report-writer)

Every specialist applies this BEFORE handing off. A handoff without strategic
reasoning is rejected.

1. **Impact test — the "so what?" rule.** Before calling anything a finding,
   answer ONE question: "What can the attacker DO with this RIGHT NOW?"
   - If the answer is "nothing actionable" → observation, not finding.
   - If the answer is "only if chained with X" → observation + chain hypothesis.
   - If the answer is "access sensitive data / escalate privileges / cause
     financial loss" → finding. Proceed to step 2.
   This applies to EVERY bug class equally. CORS, CSRF, XSS, IDOR, SSRF,
   open redirect, clickjacking, header issues — same question, same rule.
   Never report a signal without answering "so what?" first.

2. **Chain analysis.** If standalone impact is low or zero: what chain makes it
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

1. Read `bb_get_config`, the program brief, scope/policy, and `PROGRESS.md`.
   Check answered Inbox messages for the program and lead identity, then apply
   only replies tied to pending IDs in Current Work State.
   Run a targeted `graphify query` for the program and task, open only the cited
   notes, and include those note paths in the specialist handoff. Then read the
   relevant queue summary and do only enough inspection to classify the work. Retrieve only
   task-relevant Portal and Memory material; assemble the bounded context for
   each meaningful new task with `bb-context assemble` and an explicit token
   budget. Include only selected excerpts, critical evidence references, user
   constraints, and the expected result; do not pass conversation history.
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
     All hunters are tool-first per `.codex/rules/scriptkid.md` — dispatch them to RUN the
     arsenal (`.codex/skills/bb-huge/references/tool-arsenal.md`), not to work by hand.
   - `validator`: evidence and policy validation of a hypothesis.
   - `chain-builder`: proof-driven chaining of an already confirmed primitive.
   - `web3-auditor`: in-scope smart-contract analysis.
   - `report-writer`: final triage, safe reproduction, drafts, lifecycle verdict,
     and platform-ready finding rewrite.
   - `hermes-glm`: autonomous GLM overflow worker — a headless Hermes Agent on
     z.ai GLM models driven through `scripts/hermes-glm.sh` (full contract:
     `.codex/agents/hermes-glm.md`). Route to it on the lead's own judgment,
     with no operator prompt required, when any of these hold:
     - the bounded task matches no primary specialist (general heavy lifting:
       corpus digestion, tool-output triage, boilerplate grind);
     - the same branch has stalled twice — dispatch a fresh GLM pass for a
       second line of attack (payload/bypass generation, WAF evasion drafts,
       creative-chain brainstorming) while the lead re-orients;
     - the task needs sustained iteration that would burn the lead's context
       (large JS/log analysis, long multi-step pipelines);
     - extra parallel capacity is wanted for independent in-scope items —
       dispatch it N times concurrently, keeping the combined ≤10 req/s cap.
     It returns evidence to the lead like the recon/validator specialists:
     it never submits reports and never mutates portal, lifecycle, progress,
     or continuity state. The lead verifies its output before recording
     anything, exactly as for any other specialist.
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
  snapshot drafts, and rewrite submission fields under `.codex/rules/reporting.md`.
  This ownership concerns bounty findings, not synthetic/local harness evaluations.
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
  `.codex/rules/operator-questions.md`; record the returned ID and continue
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
provider turn is only a temporary yield; update Current Work State before it ends.

## Queue loop

For each independent item:

1. `bb_get_next_work_item(kind, program_id)`.
2. `bb_claim_work_item(kind, id, claimed_by=<stable session identity>)`.
3. Dispatch the matching owner with the bounded task packet, exact scope
   constraints, relevant artifact paths, the handoff contract, and any verified
   prior result or reusable dead-end lesson that changes the next action. Include
   the confidence and material alternative explanation when they affect the
   decision. Omit detailed reasoning history and failed attempts without a
   reusable lesson.
4. Review the returned evidence and permitted portal mutation.
5. Renew a long-running claim by calling `bb_claim_work_item` again with the
   same identity after each meaningful result and before 30 minutes elapse.
6. On failure, add a precise blocker note and call `bb_release_work_item` with
   the same `claimed_by`; another worker cannot release the claim.

Never place credentials, unrestricted session material, unrelated PII, or raw vault
secrets in an agent prompt. Give specialists the minimum task-scoped access they need.
Persist durable findings/claims/evidence to the portal (the source of truth — chat
history is not). Update the compact Current Work State before handoff or yield.
Apply the end-of-task memory step in `.codex/rules/memory.md` (write a durable note
only when a session produced reusable knowledge, then rebuild + retrieval-query).

## Report queue

Every report-format or program-rule change creates a report review queue for retained
findings on that platform. Dispatch `report-writer` across the full affected set,
require a draft snapshot before confirmed-report mutation, and verify every original
finding ID receives a verdict. Do not treat changing the reference file as updating
already stored reports.
