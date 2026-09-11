# Operator Inbox

The bb-huge Inbox is the durable human-in-the-loop channel. Use it only when
missing operator knowledge, approval, credentials, or a materially ambiguous
choice blocks safe progress. Do not use it for facts available from program
briefs, policy, evidence, memory, Graphify, or read-only inspection.

Do not escalate for a **test account** you can obtain yourself. Account
acquisition is self-service via `identity-manager` / the identity subsystem
(self-register with a disposable email — see
`.opencode/skills/bb-huge/references/identity-management.md`). Only escalate about
accounts when: the program's `self_registration_allowed` gate is off (needs
approval), a step needs a human the agent can't do (SMS/phone verification,
CAPTCHA), or the account is operator-only knowledge (existing privileged
credentials). Never put a password, token, or verification code in a message.

1. At session start, call `bb_list_inbox(program_id=<id>, agent=<identity>, status="answered")`
   and apply any reply whose Inbox ID is still recorded as pending in
   `.bb-hunt-progress`.
2. Ask with `bb_ask_operator`. Include `program_id`, `finding_id` when relevant,
   your real `agent` identity, `kind`, `priority`, a short subject, the exact
   decision and consequence, two or three mutually exclusive options when
   useful, and one recommended option.
3. The call is non-blocking. Record its returned Inbox ID and stop only the
   blocked branch; continue independent safe work.
4. Resume by calling `bb_get_inbox_message(id)`. Treat only `status="answered"`
   as operator direction. `dismissed` means continue without that requested
   authority or input.
5. Discord is notification-only. Never expect or consume a Discord reply; the
   portal Inbox record is the source of truth.

Never put passwords, tokens, cookies, webhook URLs, unrelated PII, or raw
private responses in an Inbox message.
