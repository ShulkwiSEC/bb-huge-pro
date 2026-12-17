---
title: "MCP Tools Reference"
tags:
  - Identity
  - MCP
  - Reference
---

# MCP Tools Reference

Seven tools in `mcp_server.py` (definitions in `TOOLS`, routing in the dispatch
block). Each is a thin wrapper over the REST API in
[02-api-reference.md](02-api-reference.md); no business logic lives in the MCP layer.

The portal must be running (`python run.py`); the MCP server is an API client using
`BB_HUGE_URL` + `DEV_KEY`.

---

## `bb_provision_identity` (GATED)

Mint a disposable email + open a new account identity so you can self-register.
→ `POST /programs/<id>/identities/provision`.

```json
{"program_id":1,"label":"attacker","email_provider":"mailtm",
 "login_url":"https://target/signup","created_by":"identity-manager"}
```
- `program_id` (required). `label` defaults `default`. `email_provider`: `mailtm|mailgw`.
- Returns the identity **with secrets** incl. the `email_address` to type into signup.
- Errors: gate off → error with `gate` field; duplicate label → 409; provider down → 502.

## `bb_read_inbox`

Read the disposable inbox to pull an OTP / magic link. No polling loop — call when you
expect the mail; retry a couple of times if empty.
→ `GET /identities/<id>/inbox`.

```json
{"id":1,"match":"target-name","extract":true}
```
- `extract:true` returns `codes` (OTP digits) + `links` (URLs) per message.

## `bb_add_identity`

Record an account you already have (operator-supplied or hand-registered) instead of
provisioning. Upserts by `(program_id, label)`. Not gated.
→ `POST /programs/<id>/identities`.

```json
{"program_id":1,"label":"given","email_provider":"manual",
 "login_username":"bob","login_secret":"...","status":"active"}
```

## `bb_list_identities`

List a program's accounts + lifecycle status. Secrets omitted unless
`include_secret:true`. → `GET /programs/<id>/identities`.

```json
{"program_id":1,"include_secret":false}
```

## `bb_get_identity`

Get one identity **with its secrets** so you can log in as it.
→ `GET /identities/<id>`.

```json
{"id":1}
```

## `bb_update_identity`

Store the login secret after registering; advance the lifecycle
(`registered→verified→active`); mark `expired`/`burned`; set phone/notes.
→ `PATCH /identities/<id>`.

```json
{"id":1,"login_username":"attacker1","login_secret":"hunter2",
 "login_url":"https://target/login","status":"active"}
```

## `bb_delete_identity`

Delete an identity (burned/duplicate). Does not touch the linked `AuthSession`.
→ `DELETE /identities/<id>`.

```json
{"id":1}
```

---

## Companion session tools (pre-existing, used together)

Capturing/reusing the actual cookie session is done with the existing session tools,
under the **same label** as the identity:

| Tool | Use |
|---|---|
| `bb_save_session` | After a successful login, save cookies/headers (usually via `bb-import-har.py`) under `label` |
| `bb_get_session` | Any fork fetches ready-to-use cookies for `(program,label)` before authenticated requests |
| `bb_update_session` | Mark `status=invalid` after a 401/redirect-to-login |
| `bb_list_sessions` / `bb_delete_session` | Inventory / cleanup |

## Discovery

- `bb_get_config` → `features.identity_vault: true` signals the subsystem is present.
- `bb_get_program_brief` → `self_registration_allowed`, `identities[]`,
  `counts.identities`.

## Full canonical sequence

```
bb_get_program_brief(program_id)                 # check self_registration_allowed
bb_provision_identity(program_id, label)         # → email_address
# ... drive signup on the target with email_address ...
bb_read_inbox(id, match="target", extract=true)  # → codes/links; submit/click
bb_update_identity(id, login_secret=.., status="verified")
# ... log in once, export HAR ...
bb_save_session(program_id, label, cookies=.., headers=..)   # status→active via update
bb_update_identity(id, status="active")
```
