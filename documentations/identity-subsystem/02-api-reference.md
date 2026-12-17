---
title: "REST API Reference"
tags:
  - Identity
  - Reference
---

# REST API Reference

All endpoints live in `app/routes/api.py`, are under `/api/v1`, and require the
`X-Dev-Key` header (or `?dev_key=`). Same auth contract as the rest of the API.

Secrets (`email_password`, `login_secret`, `login_username`) are returned **only**
when the response is `include_secret`-gated (single-get and provision return them;
list does not unless `?include_secret=1`).

---

## List identities

```
GET /api/v1/programs/<pid>/identities[?include_secret=1]
```
Returns an array of identity dicts ordered by label. Secrets omitted unless
`include_secret=1`.

```json
[
  {"id":1,"program_id":1,"label":"attacker","email_address":"ab@x.tm",
   "email_provider":"mailtm","login_username":null,"login_url":null,"phone":null,
   "status":"active","created_by":"identity-manager","notes":"",
   "created_at":"...","updated_at":"..."}
]
```

## Create / record an identity (manual, not gated)

```
POST /api/v1/programs/<pid>/identities
```
Records an account you already have (operator-supplied, or hand-registered).
**Upserts by `(program_id, label)`.** Not gated — it stores an existing account
rather than creating one on the target.

Body (all optional except behavior noted):
```json
{"label":"given","email_address":"me@corp.com","email_provider":"manual",
 "email_password":"..","login_username":"bob","login_secret":"..","login_url":"..",
 "phone":"..","status":"active","created_by":"..","notes":".."}
```
`status` is validated against `IDENTITY_STATUSES` (400 if invalid). Returns the row
with secrets, `201`.

## Provision a disposable identity (GATED)

```
POST /api/v1/programs/<pid>/identities/provision
```
Mints a disposable inbox via `mailclient.provision` and opens a new identity
(`status=email_ready`).

**Requires `program.self_registration_allowed == true`** — otherwise:
```json
HTTP 403
{"error":"self-registration is disabled for this program...","gate":"self_registration_allowed"}
```

Body:
```json
{"label":"attacker","email_provider":"mailtm","login_url":"https://target/signup",
 "created_by":"identity-manager","notes":""}
```
- `email_provider`: `mailtm` (default) or `mailgw`.
- Duplicate label → `409`.
- Email provider failure (network/API) → `502 {"error":"email provisioning failed: ..."}`.

Returns the new row **with secrets**, `201`:
```json
{"id":1,"label":"attacker","email_address":"ab@x.tm","email_provider":"mailtm",
 "email_password":"<20-char>","status":"email_ready", ...}
```

## Get one identity (with secrets)

```
GET /api/v1/identities/<iid>
```
Returns the identity **with secrets** (needed to log in). `404` if missing.

## Read the disposable inbox

```
GET /api/v1/identities/<iid>/inbox[?match=<substr>][&extract=1]
```
Reads the mailbox via `mailclient.list_messages`.

- `match` — case-insensitive substring filter over subject/from/intro.
- `extract=1` — also reads each full body and returns `codes` (OTP) + `links`
  (magic/verify URLs) per message.

`400` if the identity has no readable disposable inbox (`email_provider=manual` or no
address). `502` on provider failure.

```json
{"provider":"mailtm","address":"ab@x.tm","count":1,
 "messages":[{"id":"..","from":"noreply@target.com","subject":"Verify your email",
              "intro":"Your code is 483920","seen":false,"created_at":"..",
              "codes":["483920"],"links":["https://target/verify?t=.."]}]}
```

## Update an identity

```
PATCH /api/v1/identities/<iid>
```
Body — any subset of:
`email_address, email_provider, email_password, login_username, login_secret,
login_url, phone, status, notes, label`.
`status` validated against `IDENTITY_STATUSES` (400 if invalid). Returns updated row
with secrets.

## Delete an identity

```
DELETE /api/v1/identities/<iid>
```
Returns `{"deleted": true}`. Does **not** delete the linked `AuthSession` — remove
that separately with `DELETE /sessions/<sid>` if needed.

---

## Related endpoints touched

| Endpoint | Change |
|---|---|
| `PATCH /api/v1/programs/<pid>` | now accepts `self_registration_allowed` (bool) |
| `GET /api/v1/programs/<pid>/brief` | adds `self_registration_allowed`, `identities[]`, `counts.identities` |
| `GET /api/v1/config` | adds `features.identity_vault: true` |

## Status codes summary

| Code | When |
|---|---|
| 200 | get/list/patch/delete/inbox success |
| 201 | create/provision success |
| 400 | invalid `status`, or inbox on a manual/empty identity |
| 403 | provision while gate off |
| 404 | identity/program not found |
| 409 | provision with a label that already exists |
| 502 | disposable-email provider (mail.tm/gw) network/API failure |
