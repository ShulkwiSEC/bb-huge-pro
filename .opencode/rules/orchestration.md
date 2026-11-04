# Orchestration

The top-level session is the **lead orchestrator**. It owns routing, work claims,
Current Work State, cross-specialist review, operator questions, and the final
summary. It does not perform specialist hunting or write reports inline when a
matching primary specialist exists in `.opencode/coordinators.json`.

## Mandatory delegation (no inline specialist work)

Specialist work MUST be delegated via the `Task` tool (`subagent_type=<role>`,
e.g. `subagent_type=report-writer`) — never performed inline by the lead.
Writing a report, reproducing a finding, running a hunt checklist, or validating
a hypothesis inline instead of dispatching the matching specialist is a rule
violation. If the Task dispatch fails, record the exact error as the blocker;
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
   for existing work before creating or dispatching anything. When Observe
   collected a dispatched batch (see "Start and route" step 3), read every
   returned handoff before Orienting on any single one — forming a partial
   view after the first result and reading the rest through it recreates the
   same single-agent anchoring risk inside the lead's own reasoning.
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
attacker-mindset reference at `.opencode/skills/bb-methodology/core/mindset.md`.
Name the attacker outcome, form at most three target-specific hypotheses across
trust, state, or version boundaries, then run the cheapest test that separates
them. Tool output updates the hypotheses; a generic checklist is not a result.

When the expected proof is blind, delayed, stored for another viewer, or
otherwise asynchronous, load `.opencode/skills/webhook-oob/SKILL.md` and provision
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
with the operator's outcome as its completion criterion. In opencode, use `/goal`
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

### Strategic reasoning (before ANY handoff — hunters, validator, vulnerability-evaluator, report-writer)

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
   `bb_log_hypothesis` or `bb_create_finding_path`.

3. **Self-triage (quick validator gate).** Before every CONFIRM verdict, run the
   7-Question Gate mentally:
   - Q1: Can attacker do this RIGHT NOW with a real request? (If UUID is
     random and unguessable → attacker cannot → KILL or downchain)
   - Q6: Can impact be proved beyond "technically possible"? (If you needed to
     use a UUID you already knew → attacker doesn't know it → KILL)
   - Q7: Is this on the never-submit list?
   If any question fails, do NOT call `bb_create_finding_path`. Log as observation
   or hypothesis with the specific missing piece noted.

4. **Signal vs finding classification.**
   - `bb_log_observation` = raw signal, low confidence, or needs chaining.
     "This endpoint returns data when given a UUID." (no claim of vulnerability)
   - `bb_log_hypothesis` = stronger candidate, specific chain identified.
     "This endpoint returns PII — IF attacker can obtain UUIDs via [X], this
     is an IDOR."
   - Evidence-backed candidates go to `report-writer` for validated hypothesis
     promotion and draft preparation under `.opencode/rules/reporting.md`.
     `bb_create_finding_path` creates a draft record; it does not confirm a vulnerability.
     After `EVALUATION_REQUIRED`, preserve the hypothesis and resolve the missing
     evidence. Never route around rejection through direct creation, manual/import
     attribution, or another mutation path.
   When in doubt, log as observation. Promoting up is easy; demoting a finding
   wastes trust.

## Start and route

1. Read `bb_get_config`, the program brief, scope/policy, and `PROGRESS.md`.
   Check answered Inbox messages for the program and lead identity, then apply
   only replies tied to pending IDs in Current Work State.
   The dispatch brief (`scripts/make_brief.py`) already carries the vault notes
   the lane needs in its `## RECALLED KNOWLEDGE` section, so the lead does not
   search for them: cite the note paths the brief lists in the specialist
   handoff, and open a cited note before repeating a technique. If that section
   reports no recall, say so in the handoff rather than re-running the search
   by hand. Then read the relevant queue summary and do only enough inspection
   to classify the work. Retrieve only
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
     All hunters are tool-first per `.opencode/rules/scriptkid.md` — dispatch them to RUN the
     arsenal (`.opencode/skills/bb-huge/references/tool-arsenal.md`), not to work by hand.
   - `validator`: evidence and policy validation of a hypothesis.
   - `chain-builder`: proof-driven chaining of an already confirmed primitive.
   - `combinator-hunter`: cross-category combination of the unconfirmed
     observation backlog (facts every hunter already decided weren't
     interesting alone) — dispatch after a hunting wave produces several
     no-chain-identified observations across different vuln classes.
   - `web3-auditor`: in-scope smart-contract analysis.
   - `vulnerability-evaluator`: technical validation owner. It retrieves program
     scope/exclusions/severity/rewards, builds and runs bounded production-equivalent
     local proof with real security checks and negative controls, records reproducible
     evidence, and returns `CONFIRMED`, `CONDITIONAL`, `INVALID`, or `INCONCLUSIVE`
     with calibrated confidence. It also invokes the core for the writer's exact
     draft, but never writes or submits reports.
   - `triage-assessor`: independent read-only triage seat. Returns the Contextual
     Risk Rating, evidence-derived Severity, and Impact Summary as a
     `TRIAGE-ASSESSMENT v1` finding note. Spawnable by the lead or by any specialist
     once evidence is recorded; never nests agents or mutates lifecycle.
   - `report-writer`: independently reviews evaluator evidence, owns canonical and
     platform drafts, and predicts acceptance, severity treatment, and the reward-table-
     bounded bounty range. It never fabricates or performs missing technical validation.
3. Batch independent task keys and falsifiable branches, then dispatch their
   specialists concurrently instead of waiting for each worker before launching
   the next. Start up to three workers in parallel when there are enough
   independent tasks and the lead can review their results; use fewer for coupled,
   trivial, or review-heavy work. Claim every Portal item and assemble every
   bounded packet before dispatch. Collect the batch results, verify them, then
   plan the next wave. Workflows are only for finite, repeatable batches with
   explicit inputs, evidence, aggregation, and stop conditions.

## Ownership

- The lead claims queue items before dispatch and releases them after failure or
  timeout. A successful mutation must move the item out of its ready state.
- One item has one primary owner. The single exception to "no helper-spawned
  agents" is `triage-assessor`, which the lead or any specialist may spawn for a
  finding with recorded evidence; it is a leaf and spawns nothing. Otherwise helpers may not spawn children, claim work,
  modify lifecycle state, contact platforms, or submit reports.
- Recon, validation, chaining, and Web3 specialists return evidence to the lead.
  For each candidate, the lead mediates one sequential contract: technical validation
  by `vulnerability-evaluator`; independent review and canonical drafting by
  `report-writer`; exact-draft `vuln-eval-2` invocation by `vulnerability-evaluator`;
  final readiness/prediction handoff by `report-writer`. A current
  `triage-assessor` assessment must exist before the writer drafts. The evaluator owns no prose
  draft, the writer owns no missing technical proof, and only the portal core owns
  lifecycle state and authoritative severity.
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
Apply the end-of-task memory step in `.opencode/rules/memory.md` (write a durable note
only when a session produced reusable knowledge, then rebuild + retrieval-query).

## Report queue

Every report-format or program-rule change creates a report review queue for retained
findings on that platform. Dispatch `report-writer` across the full affected set,
require a draft snapshot before confirmed-report mutation, and verify every original
finding ID receives a verdict. Do not treat changing the reference file as updating
already stored reports.
