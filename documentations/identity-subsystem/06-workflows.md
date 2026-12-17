---
title: "Workflows"
tags:
  - Identity
  - Playbook
---

# Workflows

Concrete end-to-end recipes for humans (portal UI) and agents (MCP).

## A. Agent self-registration (single account)

```
1. bb_get_program_brief(program_id)
   → confirm self_registration_allowed == true (else: escalate once, stop this branch)

2. bb_provision_identity(program_id, label="attacker")
   → returns email_address, status=email_ready

3. Drive the target signup form with that email (browsermcp preferred; curl for
   plain JSON APIs). Choose+remember a strong password.
   bb_update_identity(id, login_url=.., status="registered")

4. bb_read_inbox(id, match="<target name>", extract=true)
   → pull codes[0] (OTP) or links[0] (magic/verify link); submit/click it
   → retry a couple of times if the inbox is still empty (no polling loop)
   bb_update_identity(id, status="verified")

5. bb_update_identity(id, login_username=.., login_secret=..)

6. Log in once in a real browser → export HAR →
   python .opencode/skills/bb-huge/scripts/bb-import-har.py <har> --program-id <id> --label attacker
   (or bb_save_session directly). Then bb_update_identity(id, status="active").

7. Every other fork: bb_get_session(program_id, "attacker") — reuse, never re-login.
```

## B. Two accounts for an authorization bug (IDOR/BOLA/priv-esc)

Provision the pair up front — one account proves almost nothing.

```
bb_provision_identity(program_id, label="attacker")
bb_provision_identity(program_id, label="victim")
# register + verify + capture a session for EACH (steps 3–6 above, per label)
```
Then test cross-account: does `attacker`'s session reach `victim`'s objects? Labels
are free-form: `admin`/`low-priv`, `tenant-a`/`tenant-b`, etc.

## C. Record an operator-supplied / hand-made account

No gate needed — you're storing an existing account, not creating one.

```
bb_add_identity(program_id, label="given", email_provider="manual",
                login_username="bob", login_secret="...", status="active")
```

## D. Session went stale (fork hit 401 / redirect-to-login)

```
bb_update_session(id=<session id>, status="invalid")     # signal consumers
# identity-manager re-logs-in, re-captures HAR under the SAME label
bb_update_identity(id, status="active")                  # or "expired" if blocked
```

## E. Account burned (locked/banned/rate-limited)

```
bb_update_identity(id, status="burned", notes="429 after N logins")
bb_delete_identity(id)                # if it carries no useful research trail
bb_provision_identity(program_id, label="attacker2")     # fresh label
```

## F. Human-only steps (return as a blocker, don't force)

- **SMS/phone/2FA-over-phone** — store the number on `phone`, hand a blocker to the
  lead → operator supplies/receives the code.
- **CAPTCHA / anti-automation** — do not attempt to defeat; escalate or fall back to
  an operator account (workflow C). Attempting to defeat these is often itself a
  policy violation.

## Portal UI (human)

Program detail → **Identities** tab:

- **Self-registration banner** — ENABLED/DISABLED chip + an Enable/Disable toggle
  (the gate). Provision is disabled in the UI until enabled.
- **+ Provision disposable account** — label + provider (mail.tm/mail.gw) + optional
  login URL → mints an inbox (needs the portal host to have outbound network).
- **+ Add existing account** — label + username + secret + status + login URL + notes.
- **Per-account row** — label chip, status badge, email, provider, a status dropdown
  (advance lifecycle inline), and Delete. Secrets are never shown in the UI — read
  them via API/MCP with `include_secret`.

## Where the pieces land

| Thing | Lives in |
|---|---|
| The account (email, login secret, status) | `Identity` (`bb_get_identity`) |
| The live cookie session | `AuthSession` (`bb_get_session`), same label |
| A loose API key/token (not an account) | `Credential` (`bb_add_credential`) |
| An approval/SMS/CAPTCHA blocker | Operator Inbox (`bb_ask_operator`) |
