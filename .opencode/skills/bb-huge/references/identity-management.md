# Identity Management — Self-Register, Don't Ask

The reason we kept stalling: a target needs a logged-in account, none is stored,
and the agent stops to ask the operator. This subsystem removes that stall. An
**Identity** is a self-managed account on a target: disposable email + inbox
access + login secret + a lifecycle status, scoped to `(program, label)`.

## When to use it

- A target's interesting surface is behind login and no session/credential is stored.
- You need a **second** account (attacker vs victim) to prove IDOR/BOLA/priv-esc.
- An existing account got locked/rate-limited (`status=burned`) and you need a fresh one.

### Intigriti exception

For an Intigriti program, use the platform's **Bug Bounty Tester Account Mail**
`<intigriti_username>@intigriti.me` as the login identifier when supplied. For
this operator that is `shulkwisec@intigriti.me`. Record it with
`bb_add_identity(..., email_provider="manual")`; do not call
`bb_provision_identity` just to recreate this address. The address is not an
inbox credential, so request or retrieve the target password, verification
channel, and session independently.

Don't use it to farm accounts for volume, to evade a target's abuse controls, or
on any program where policy forbids account creation. That's what the gate enforces.

## The gate

`bb_provision_identity` requires `self_registration_allowed=true` on the
program. If it is off, ask once through `bb_ask_operator`, record the Inbox ID,
and continue independent work. Recording an operator-supplied account with
`bb_add_identity` remains unrestricted.

## Reading stored accounts & sessions

Every account and captured session for a program is mirrored in plaintext to
`secrets.md` in the program workspace (`programs/<slug>/secrets.md`, git-ignored),
refreshed by the portal on every change. Just `cat` it — no MCP call needed — to
get email/login creds and reusable cookies/headers. It is a READ mirror of the
portal DB: save new state with `bb_save_session` / `bb_update_identity` (which
refresh the file); hand edits to it are overwritten.

## Registration flow (the loop)

1. **Provision** — `bb_provision_identity(program_id, label="attacker")`.
   Returns a disposable email address (mail.tm/mail.gw). Status → `email_ready`.
2. **Sign up** — drive the target's signup form with that email (browsermcp for
   real navigation/CSRF/JS; curl only for simple JSON APIs). Set the password
   *you* chose. Status → `registered` (`bb_update_identity`).
3. **Verify** — `bb_read_inbox(id, match="<target name>", extract=true)`. Pull the
   OTP code or magic link from `codes`/`links`, submit/click it. No polling loop —
   call when you expect the mail to have landed; retry a couple of times if empty.
   Status → `verified`.
4. **Store the secret** — `bb_update_identity(id, login_username=..., login_secret=..., login_url=...)`.
5. **Capture the session** — after a successful login, save cookies/headers with
   `bb_save_session(program_id, label="attacker", ...)` under the **same label**
   (usually via `bb-import-har.py`). Status → `active`. Every other fork now
   reuses it with `bb_get_session` — nobody logs in twice.

## Multiple accounts per program

One account proves almost no authorization bug. Provision the pair up front:

```
bb_provision_identity(program_id=7, label="attacker")
bb_provision_identity(program_id=7, label="victim")
```

Then test cross-account: does attacker's session reach victim's objects? Labels
are free-form — `admin`, `low-priv`, `tenant-a`/`tenant-b` for multi-tenant.

## What still needs a human

The agent handles email OTP/magic-link end to end. It **cannot** do:

- **SMS / phone verification, phone-gated 2FA** — no phone number. Escalate via
  `bb_ask_operator`, store the number on the identity (`phone`), continue.
- **CAPTCHA / anti-automation challenges** — don't try to defeat these; that's
  often itself a policy violation. Escalate or fall back to an operator account.

Record the blocker on the identity `notes` and in continuity, then move on to
independent work instead of blocking the whole session.

## Lifecycle reference

`email_ready → registered → verified → active → (expired | burned)`

- `expired`: inbox/session went stale — re-verify or re-capture before reuse.
- `burned`: account locked/banned/rate-limited — never reuse; `bb_delete_identity`
  and provision a fresh label.

## Safety / discipline

- Never weaken scope, rate-limit, or approval rules to obtain an account.
- Secrets (email password, login secret) are returned only with `include_secret`;
  never paste them into notes, Inbox messages, or agent prompts.
- mail.tm stores mail in plaintext on their servers — fine for throwaway target
  accounts, never for anything sensitive.
- External submission/follow-up still always needs the operator; a self-registered
  account is for testing, not for acting on the operator's behalf.

See also: [[bb-browser-and-sessions.md]] (HAR capture → reusable session),
[[inbox.md]] (operator escalation), `.opencode/rules/operator-questions.md`.
