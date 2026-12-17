---
title: "Troubleshooting"
tags:
  - Identity
  - Operations
---

# Troubleshooting

Symptom → cause → fix. Server-side logs: the portal logs normally; the MCP server
logs to `mcp_server.log` (never stdout).

## Provision returns 403 `{"gate":"self_registration_allowed"}`
**Cause:** the program's gate is off (default).
**Fix:** operator enables it — UI "Identities" tab → Enable, or
`PATCH /programs/<id> {"self_registration_allowed":true}`. If policy forbids account
creation, that's correct behavior — use `bb_add_identity` for an operator account
instead.

## Provision returns 502 `email provisioning failed: ...`
**Cause:** the portal host can't reach api.mail.tm / api.mail.gw, or the provider is
down / rate-limiting (8 QPS/IP).
**Fix:** check outbound HTTPS from the portal host (`curl https://api.mail.tm/domains`);
retry; try `email_provider:"mailgw"`; slow down if you're minting many. If blocked
entirely, fall back to `bb_add_identity` or an external temp-mail MCP.

## Provision returns 409 `label ... already exists`
**Cause:** an identity with that `(program,label)` already exists.
**Fix:** use a different label (`attacker2`), or read the existing one with
`bb_list_identities` / `bb_get_identity`.

## Provision 502 with a 422 mention (`address rejected`)
**Cause:** mail.tm rejected the generated local part (rare collision/policy).
**Fix:** retry — a new random address is generated each call.

## `bb_read_inbox` returns 400 `no readable disposable inbox`
**Cause:** the identity is `email_provider:"manual"` or has no `email_address`.
**Fix:** manual identities have no inbox to read. Only provisioned (mailtm/mailgw)
identities support inbox reads.

## Inbox is empty right after signup
**Cause:** the verification email hasn't arrived yet, or the target sent nothing.
**Fix:** wait a few seconds and call again (no polling loop needed); retry 2–3 times.
Use `match` to filter by sender/subject. Confirm the target actually accepted the
disposable domain at signup (some reject known disposable domains — see below).

## Target rejects the signup email ("disposable addresses not allowed")
**Cause:** the target blocklists mail.tm/mail.gw domains.
**Fix:** try the other provider; if both are blocked, this account can't be
self-registered — escalate to the operator for an account (`bb_add_identity`,
`email_provider:"manual"`), or wire an external temp-mail MCP whose domains aren't
blocklisted.

## `extract=1` returns no `codes` but the email has a number
**Cause:** the code is <4 or >8 digits, or embedded in a token/word the regex skips
(`_CODE_RE` rejects 2–3 digit noise and non-grouped long strings).
**Fix:** read the message body directly (`codes`/`links` are best-effort); the full
`intro`/body text is in the message. For magic-link flows use `links`.

## A fork gets 401 / redirect-to-login using a stored session
**Cause:** the captured `AuthSession` expired.
**Fix:** `bb_update_session(status="invalid")`; identity-manager re-logs-in and
re-captures under the same label; set the identity back to `active`. See
[06-workflows.md](06-workflows.md) §D.

## PATCH identity returns 400 `status must be one of [...]`
**Cause:** invalid `status` value.
**Fix:** use an `IDENTITY_STATUSES` value: `email_ready, registered, verified, active,
expired, burned`.

## New columns/table missing after upgrade (`no such column self_registration_allowed`)
**Cause:** migration didn't run (it runs automatically in `create_app`).
**Fix:** restart the portal (`python run.py`) — `run_migrations()` applies
`20260906_identities` on startup. Verify:
```bash
sqlite3 <db> "SELECT version FROM schema_migrations WHERE version='20260906_identities';"
sqlite3 <db> ".schema identities"
```
Migrations are additive and idempotent; re-running is safe.

## Agent still stops and asks for an account
**Cause:** stale context — the agent didn't load the new skill/rules.
**Fix:** ensure `.opencode/opencode.md`, `SKILL.md`, and `.opencode/rules/*` are the updated
versions; the lead should dispatch `identity-manager` for authenticated work. Confirm
`bb_get_config` shows `identity_vault: true` and the brief shows
`self_registration_allowed`.

## MCP tool "not found"
**Cause:** the MCP server wasn't restarted after the code change.
**Fix:** restart the MCP server so it re-reads `TOOLS`. Confirm the portal is running
(the MCP server needs it). Check `mcp_server.log`.

## UI "Identities" tab missing / template error
**Cause:** stale template or wrong branch.
**Fix:** the tab is in `app/templates/programs/detail.html`; the routes are in
`app/routes/programs.py`. Restart the portal. Compile-check:
`python -c "from app import create_app; ..."` (see [09-evaluation.md](09-evaluation.md)).
