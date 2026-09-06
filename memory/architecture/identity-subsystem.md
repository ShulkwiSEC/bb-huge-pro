---
type: architecture
status: current
tags: [identity, accounts, auth, self-registration, temp-email, vault]
---

# Identity Subsystem — Self-Managed Target Accounts

The layer that lets an agent self-register on a target instead of stopping to
ask the operator for a login. An **Identity** (`app/models.py`, table
`identities`) is one account ON a target: disposable email + inbox access +
login secret + lifecycle status, scoped to `(program, label)`. Many per program
via distinct labels (`attacker`, `victim`, `admin`) — required to prove
IDOR/BOLA/priv-esc, which one account can't.

Lifecycle: `email_ready → registered → verified → active → (expired | burned)`.

Pieces:
- `app/mailclient.py` — pluggable disposable-email client (mail.tm / mail.gw;
  free, no API key, 8 QPS). `provision`, `list_messages`, `extract_secrets`
  (OTP codes + magic links). Plaintext at their end → throwaway accounts only.
- REST: `POST /programs/<id>/identities/provision` (gated), `.../identities`
  (manual add, upsert by label), `GET /identities/<id>/inbox?extract=1`,
  `PATCH/DELETE /identities/<id>`. Secrets returned only with `include_secret`.
- MCP: `bb_provision_identity`, `bb_read_inbox`, `bb_add_identity`,
  `bb_list_identities`, `bb_get_identity`, `bb_update_identity`,
  `bb_delete_identity`.
- UI: program detail "Identities" tab (status, provision, manual add, toggle).

**Gate**: `programs.self_registration_allowed` (default off). Provision refuses
with 403 until the operator enables it — creating accounts can violate a
target's ToS/scope. Off → escalate once via [[operator-inbox]], continue other
work. The program brief surfaces the flag + identity list.

Captured cookie sessions stay in `AuthSession` under the **same label** (reused
via `bb_get_session`); this table owns the account itself. SMS/phone + CAPTCHA
are the only steps still needing a human.

**Owner agent**: `identity-manager` (`.claude/agents/identity-manager.md`, in
`coordinators.json`) is the only specialist that provisions accounts and mutates
identity/session state. The lead dispatches it for an `auth-access` work item
(target needs a login / a second account, none active); other specialists consume
the result read-only by label. It's gated the same way — off → return blocker,
lead escalates. Rules: [[orchestration]] + `.claude/rules/operator-questions.md`
(accounts are self-service; don't escalate for one you can self-provision).

SOP: `.claude/skills/bb-huge/references/identity-management.md`.
See [[operator-inbox]], [[repo-architecture]].
