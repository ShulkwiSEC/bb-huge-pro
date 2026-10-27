# Operator Inbox

The bb-huge Inbox is the durable human-in-the-loop channel. Use it only when
missing operator knowledge, approval, credentials, or a materially ambiguous
choice blocks safe progress. Do not use it for facts available from program
briefs, policy, evidence, memory, Graphify, or read-only inspection.

Do not escalate for a **test account** you can obtain yourself. Account
acquisition is self-service via `identity-manager` / the identity subsystem
(self-register with a disposable email — see
`.opencode/skills/bb-huge/references/identity-management.md`). Only escalate about
accounts when: the program's `self_registration_allowed` gate is off, a step
needs a human the agent can't do (SMS/phone verification,
CAPTCHA), or the account is operator-only knowledge (existing privileged
credentials). Never put a password, token, or verification code in a message.

1. At session start, call `bb_list_inbox(program_id=<id>, agent=<identity>, status="answered")`
   and apply any reply whose Inbox ID is still recorded as pending in
   `PROGRESS.md`.
2. Ask with `bb_ask_operator`. Include `program_id`, `finding_id` when relevant,
   your real `agent` identity, `kind`, `priority`, a short subject, the exact
   decision and consequence, two or three mutually exclusive options when
   useful, and one recommended option.
3. The call is non-blocking. Record its returned Inbox ID and stop only the
   blocked branch; continue independent safe work. When no independent work
   remains and the current provider turn should stay attached, call
   `bb_wait_for_operator(id, timeout_seconds)` once with a bounded timeout. Its
   tool result injects an answer into the waiting turn; a timeout is not an
   answer and must record the pending question, blocker, and next action in
   `PROGRESS.md`.
4. Resume a later turn by calling `bb_get_inbox_message(id)`. Treat only `status="answered"`
   as operator direction. `dismissed` means continue without that requested
   authority or input.
5. Discord is notification-only. Never expect or consume a Discord reply; the
   portal Inbox record is the source of truth.

Never put passwords, tokens, cookies, webhook URLs, unrelated PII, or raw
private responses in an Inbox message.

## Known-exploit flag

Know-how for a weakness category is general; knowledge of a specific,
already-published exploit against a specific software version is not — acting
on it autonomously is not reversible the way testing a hypothesis is. When a
specialist identifies an exact software+version match to a published CVE or
public exploit, it does not run that exploit. It logs the observation and
sends `bb_ask_operator` with `kind="known-exploit-flag"` naming the exact
software, version, and CVE/advisory, then stops that branch and continues
other independent work pending the operator's reply. The available knowledge
does not by itself authorize acting on it.

On an `answered` reply that authorizes exploit development, the lead
dispatches the same vuln-class hunter already working that asset (or
`chain-builder` if the primitive is already confirmed and this is an
escalation), with an added instruction to load the `analyze-cve` and
`03-exploit-development` skills for that exact CVE, build and run the
exploit as a local-equivalent proof, and hand the result to
`vulnerability-evaluator` for real TestRuns — same evidence bar as any other
candidate, nothing here replaces `reporting.md`'s validation sequence. A
`dismissed` reply means continue without building the exploit; do not retry
the ask for the same CVE on the same asset.

## Global tester-account preference

Across all programs, do not ask the operator to provide a unique tester account
when one was not received. For an in-scope target:

1. If public self-registration is available, create a test account and sign in
   using safe, manual, non-destructive steps.
2. If self-registration or sign-in is unavailable, continue unauthenticated
   testing directly.
3. Treat missing operator credentials as a branch constraint, not a global
   blocker. If registration requires human-only SMS, phone verification, or
   CAPTCHA, skip that authenticated branch and continue with public testing.
4. Do not repeat the tester-account question. Keep any identity provider,
   callback, or API host inside the program's explicit scope.
