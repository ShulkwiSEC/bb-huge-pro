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
- `app/services/mailclient.py` — pluggable disposable-email client (mail.tm / mail.gw;
  free, no API key, 8 QPS). `provision`, `list_messages`, `extract_secrets`
  (OTP codes + magic links). Plaintext at their end → throwaway accounts only.
- REST: `POST /programs/<id>/identities/provision` (gated), `.../identities`
  (manual add, upsert by label), `GET /identities/<id>/inbox?extract=1`,
  `PATCH/DELETE /identities/<id>`. Secrets returned only with `include_secret`.
- MCP: `bb_provision_identity`, `bb_read_inbox`, `bb_add_identity`,
  `bb_list_identities`, `bb_get_identity`, `bb_update_identity`,
  `bb_delete_identity`.
- UI: program detail "Identities" tab (status, provision, manual add).

**No gate**: self-registration is always available — `bb_provision_identity`
provisions without operator approval. Don't stop to ask for a test account; just
register one within the program's scope/ToS. The program brief surfaces the
identity list.

Captured cookie sessions stay in `AuthSession` under the **same label** (reused
via `bb_get_session`); this table owns the account itself. SMS/phone + CAPTCHA
are the only steps still needing a human.

**Workspace file mirror** (added 2026-09-11): every identity + session is written
in plaintext to `programs/<slug>/secrets.md`, refreshed by the portal on each
identity/session change (`write_program_secrets` in `app/workspaces.py`, wired into
the API + web routes). Agents `cat` that file instead of an MCP call; DB stays the
single source of truth (file is a read mirror, not hand-edited). Workspace dirs are
git-ignored so plaintext is safe. Existing programs get the file on their next
identity/session change.

**Owner agent**: `identity-manager` (`.opencode/agents/identity-manager.md`, in
`coordinators.json`) is the only specialist that provisions accounts and mutates
identity/session state. The lead dispatches it for an `auth-access` work item
(target needs a login / a second account, none active); other specialists consume
the result read-only by label. No gate — accounts are self-service.
Rules: [[orchestration]] + `.opencode/rules/operator-questions.md`
(accounts are self-service; don't escalate for one you can self-provision).

SOP: `.opencode/skills/bb-huge/references/identity-management.md`.
See [[operator-inbox]], [[repo-architecture]].
