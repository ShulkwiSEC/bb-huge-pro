# Orchestration

The top-level session is the **lead orchestrator**. It owns routing, work claims,
program continuity, cross-specialist review, operator questions, and the final
summary. It does not perform specialist hunting or write reports inline when a
matching primary specialist exists in `.claude/coordinators.json`.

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
  lifecycle). It is gated by `self_registration_allowed`: if that flag is off it must
  not provision — it returns a blocker and the lead owns the `bb_ask_operator`
  approval. It never flips the gate. Other specialists consume the result read-only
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

## Queue loop

For each independent item:

1. `bb_get_next_work_item(kind, program_id)`.
2. `bb_claim_work_item(kind, id, claimed_by=<stable session identity>)`.
3. Dispatch the matching owner with the full item, compact program brief, exact
   scope constraints, relevant artifact paths, and the handoff contract.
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
