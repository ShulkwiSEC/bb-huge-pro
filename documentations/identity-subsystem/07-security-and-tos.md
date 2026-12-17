---
title: "Security, Legal & ToS"
tags:
  - Identity
  - Policy & Scope
---

# Security, Legal & ToS

This subsystem creates accounts on third-party targets and stores their credentials.
Read this before enabling it broadly.

## The gate: `self_registration_allowed`

- **Per-program boolean, default `false`.** No agent can provision an account on a
  program until an operator flips it on (UI toggle or `PATCH /programs/<id>`).
- Enforced server-side in `provision_identity` (HTTP 403 with `gate` field) — not just
  documented in the skill. An agent physically cannot self-register while it's off.
- **Why it exists:** creating accounts on a target — especially multiple, or via
  automation, or with disposable emails — can violate the target's Terms of Service
  and sometimes a bug bounty program's own rules. That's a per-program legal/policy
  decision an operator must make, not something to infer from "we're allowed to hunt."
- When off, the agent escalates once via `bb_ask_operator` and continues other work;
  it never enables the gate itself.

**Operator guidance:** before enabling, confirm the program's policy actually permits
account creation / automated registration / disposable emails. Some programs
explicitly forbid one or more of these.

## Secrets handling

- Stored under `*_encrypted` columns and returned **only** with `include_secret`
  (single-get and provision responses; `?include_secret=1` on list). The list default
  omits them.
- **Never** put a password, token, cookie, or verification code into: identity
  `notes`, an Operator Inbox message, a specialist agent prompt, or a handoff.
  Reference an account by **label + ID**.
- The `identity-manager` agent and the rules restate this; the operator-questions rule
  forbids secrets in Inbox messages.

## ⚠️ Plaintext-at-rest caveat

The `*_encrypted` column names follow bb-huge's existing convention, but **bb-huge
has no at-rest encryption today** — `Credential`, `AuthSession`, and `Identity` all
store secrets as plaintext in the SQLite DB. (The `SKILL.md` "Fernet AES-128" line is
aspirational; no crypto exists in the code.)

Implications:
- Protect the SQLite file and backups like the secret material they contain.
- Anyone with `DEV_KEY` can read secrets via `include_secret`.
- If you need real encryption, it should be added to the **whole vault**, not just
  this table — see [10-upgrading.md](10-upgrading.md).

## Disposable-email privacy

mail.tm / mail.gw store received mail in plaintext on their servers, readable by
anyone with the mailbox password (which we hold). Therefore:
- Use it only for **throwaway target accounts**.
- Never route password resets for real/operator accounts, or anything sensitive,
  through a disposable inbox.

## Scope & abuse boundaries (unchanged, reinforced)

- Only create accounts on assets in the active program's scope.
- Never weaken scope, rate-limit, privacy, or approval rules to obtain an account.
- Don't farm accounts for volume, or use self-registration to evade a target's abuse
  or rate controls — that inverts the tool's purpose and likely breaks policy.
- CAPTCHA/anti-automation defeat is out of bounds — escalate instead.
- A self-registered account is for **testing**, not for acting on the operator's
  behalf. External submission/follow-up still always requires the operator.

## Attack-surface note (the portal itself)

- The provision/inbox endpoints make **outbound** HTTPS calls to mail.tm/mail.gw
  triggered by an authenticated (`X-Dev-Key`) request. They don't fetch
  attacker-controlled URLs, so they're not an SSRF primitive by themselves; the
  `email_provider` is constrained to the `PROVIDERS` allowlist.
- `provision`/inbox failures are caught and returned as `502`, never a stack trace.
