# Identities & Credentials

Self-managed target accounts (identities) and stored program secrets (credentials) are
different things: an identity is an account *on the target*; a credential is any secret you
need to remember (API key, token, operator-supplied password).

## Identities — self-managed target accounts

If a target needs authentication and no controlled account exists yet, self-register
instead of stopping to ask the operator — but only when the program's self-registration
gate (`self_registration_allowed`, from `bb_get_context`/program notes) permits it.

### bb_provision_identity

Mints a disposable email inbox and opens a new account identity. Returns the email address
to type into the target's signup form.

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `label` | string | no, default `default` | `attacker\|victim\|admin\|low-priv` — use distinct labels for IDOR/BOLA/priv-esc, one account can't prove those |
| `email_provider` | enum | no, default `mailtm` | `mailtm\|mailgw` |
| `login_url` | string | no | for your own reference |
| `created_by` | string | no | your agent identity |
| `notes` | string | no | |

```json
{"tool": "bb_provision_identity", "args": {"program_id": 1, "label": "victim", "login_url": "https://app.acme.com/signup", "created_by": "opencode"}}
```

**Full flow after provisioning:** drive signup (browser/curl) → `bb_read_inbox` to pull the
OTP/verification link → confirm it → `bb_update_identity` to store the login secret and
advance status → `bb_save_session` under the **same label** → `bb_update_identity` again to
set `status=active`. Every other subagent then reuses it via `bb_get_session` — never
re-log-in per fork.

### bb_read_inbox

No polling loop — call when you expect the mail to have arrived.

| Param | Type | Required | Notes |
|---|---|---|---|
| `id` | integer | yes | identity id |
| `match` | string | no | substring filter on subject/from/intro |
| `extract` | boolean | no | also pull OTP codes + links out of message bodies |

```json
{"tool": "bb_read_inbox", "args": {"id": 9, "match": "acme", "extract": true}}
```

### bb_add_identity

Record an account you already have — operator-supplied, or hand-registered where no
readable disposable inbox exists. Not gated by `self_registration_allowed`. Upserts by
`(program_id, label)`.

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `label` | string | no, default `default` | |
| `email_provider` | enum | no, default `manual` | `mailtm\|mailgw\|manual` |
| `email_address`, `email_password`, `login_username`, `login_secret`, `login_url`, `phone`, `notes` | string | no | |
| `status` | enum | no | `email_ready\|registered\|verified\|active\|expired\|burned` |
| `created_by` | string | no | |

```json
{"tool": "bb_add_identity", "args": {
  "program_id": 1, "label": "admin", "email_provider": "manual",
  "login_username": "admin-test@acme.com", "login_secret": "<operator-supplied password>",
  "status": "active", "created_by": "opencode"
}}
```

### bb_list_identities / bb_get_identity

```json
{"tool": "bb_list_identities", "args": {"program_id": 1}}
```
```json
{"tool": "bb_get_identity", "args": {"id": 9}}
```
`bb_list_identities` takes `include_secret` (boolean) — secrets omitted by default.
`bb_get_identity` always returns secrets (email password, login secret) so you can log in.

### bb_update_identity

Store the login secret after registering, advance lifecycle status, or mark
`expired`/`burned`.

| Param | Type |
|---|---|
| `id` | integer, required |
| `login_secret`, `login_username`, `login_url`, `phone`, `notes` | string |
| `status` | enum `email_ready\|registered\|verified\|active\|expired\|burned` |

```json
{"tool": "bb_update_identity", "args": {"id": 9, "login_secret": "G3neratedPW!2026", "status": "active"}}
```

### bb_delete_identity

Does **not** touch the linked session — delete that separately with `bb_delete_session` if
needed.

```json
{"tool": "bb_delete_identity", "args": {"id": 9}}
```

**Human-only steps** (SMS/phone verification, CAPTCHA, phone-gated 2FA) can't be done by the
agent — escalate via `bb_ask_operator` (see `inbox-and-reports.md`), store the phone on the
identity, and continue other work.

## Credentials vault

Plain text storage — this is a personal single-operator portal, not an encryption vault.
Treat stored credentials as sensitive regardless: never echo `secret_encrypted` into notes,
logs, or operator messages.

### bb_add_credential

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `label` | string | yes | |
| `secret_encrypted` | string | yes | the actual secret value, despite the name — not auto-encrypted |
| `credential_type` | enum | no, default `password` | `password\|api_key\|token\|ssh_key\|other` |
| `username_encrypted`, `url`, `notes` | string | no | |
| `active` | boolean | no, default `true` | |

```json
{"tool": "bb_add_credential", "args": {"program_id": 1, "label": "internal-api-key", "credential_type": "api_key", "secret_encrypted": "sk_live_...", "url": "https://api.acme.com"}}
```

### bb_list_credentials

Labels + metadata only — secrets never exposed through this call.

```json
{"tool": "bb_list_credentials", "args": {"program_id": 1}}
```

### bb_delete_credential

```json
{"tool": "bb_delete_credential", "args": {"id": 4}}
```
