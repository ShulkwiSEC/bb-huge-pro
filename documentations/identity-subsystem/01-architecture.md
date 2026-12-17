---
title: "Architecture"
tags:
  - Identity
  - Architecture
---

# Architecture

## Where it sits

The subsystem reuses three things bb-huge already had and adds one missing layer.

| Existing (reused) | Role |
|---|---|
| `Credential` (`app/models.py`) | Vault for non-account secrets (API keys, tokens) |
| `AuthSession` (`app/models.py`) | Captured cookie/header session per `(program, label)`, HAR-imported, consumed via `bb_get_session` |
| Operator Inbox (`bb_ask_operator`) | Durable human-in-the-loop channel for approvals/blockers |

| New (this subsystem) | Role |
|---|---|
| `app/services/mailclient.py` | Provision a disposable inbox and read it (OTP/magic link) |
| `Identity` (`app/models.py:813`) | The account record: email + inbox access + login secret + lifecycle |
| `programs.self_registration_allowed` (`app/models.py:209`) | Per-program ToS/scope gate |

The division of labor: **`AuthSession` = the live session (cookies)**,
**`Credential` = loose secrets**, **`Identity` = the account itself** (who it is, how
to log in again, where it is in its lifecycle). An identity and its session share the
same `(program, label)` key so they line up.

## Data model

### `Identity` (table `identities`)

One row per `(program_id, label)` — enforced by a unique index. Fields:

| Column | Notes |
|---|---|
| `id` | PK |
| `program_id` | FK → `programs.id`, cascade delete |
| `label` | `default`, or `attacker`/`victim`/`admin`/… for multi-account |
| `email_address` | disposable address, or a manual one |
| `email_provider` | `mailtm` \| `mailgw` \| `manual` (`IDENTITY_PROVIDERS`) |
| `email_password_encrypted` | password to the disposable mailbox |
| `email_token_encrypted` | cached bearer token for the mailbox API |
| `login_username_encrypted` | target-account username/email |
| `login_secret_encrypted` | target-account password/token |
| `login_url` | target signup/login URL (reference) |
| `phone` | for SMS-gated flows (operator supplies the number) |
| `status` | `IDENTITY_STATUSES` (see below) |
| `created_by` | agent identity or `web-ui` |
| `notes` | free text |
| `created_at` / `updated_at` | timestamps |

> **Naming caveat:** the `*_encrypted` columns follow the existing vault convention
> but store **plaintext** — bb-huge has no at-rest crypto today (see
> [07-security-and-tos.md](07-security-and-tos.md) and
> [10-upgrading.md](10-upgrading.md)). Read access is gated by `include_secret`.

`Identity.to_dict(include_secret=False)` returns metadata always; secrets
(`email_password`, `login_secret`, `login_username`) only when `include_secret=True`.

### `Program.self_registration_allowed`

`Boolean, default False`. The gate. When false, `provision` is refused (HTTP 403 /
MCP error). See [07-security-and-tos.md](07-security-and-tos.md).

### Lifecycle (`IDENTITY_STATUSES`)

```
email_ready → registered → verified → active → (expired | burned)
```

| Status | Meaning |
|---|---|
| `email_ready` | disposable inbox provisioned, not yet used on the target |
| `registered` | signup submitted, awaiting email/OTP verification |
| `verified` | email/OTP confirmed, credentials work |
| `active` | usable for hunting; cookie session captured under the same label |
| `expired` | inbox/session stale — re-verify/re-capture before reuse |
| `burned` | locked/banned/rate-limited — never reuse |

## Request / data flow (self-registration)

```
agent/UI ── bb_provision_identity ──► API ── mailclient.provision ──► mail.tm
                                        │         (GET /domains, POST /accounts, POST /token)
                                        └─► INSERT Identity(status=email_ready)  ◄── returns address+secret

agent drives target signup (browsermcp/curl) using that email
      │
      ├─ bb_read_inbox ──► API ── mailclient.list_messages ──► mail.tm (GET /messages[/{id}])
      │                                └─ extract_secrets() → codes[], links[]
      │
      ├─ submit OTP/click link on target  → status=verified
      ├─ bb_update_identity(login_secret, status) 
      └─ log in once → HAR → bb_save_session(same label)  → AuthSession row, status=active

any other fork ── bb_get_session(program,label) ──► reuses cookies, never logs in again
```

## Portal integration points

- **`GET /programs/<id>/brief`** now returns `self_registration_allowed`, a full
  `identities` list, and `counts.identities` — so an agent sees accounts + the gate
  at session start.
- **`GET /config`** advertises `features.identity_vault: true`.
- **Program detail UI** gains an "Identities" tab.

## Design decisions (and the alternatives rejected)

| Decision | Why | Rejected alternative |
|---|---|---|
| Built-in mail.tm client | Inbox stays in our vault/audit trail; no third-party egress of target verification emails; free, no key | Wiring an external temp-mail MCP (egress + external dep + some premium) |
| New `Identity` table | Clean lifecycle + audit; keeps "an account" distinct from "a secret"/"a session" | Overloading `Credential` with email/status columns (conflates concepts) |
| Per-program opt-in gate, default off | Creating accounts can violate a target's ToS/scope — a real, program-specific decision | "Always allow, warn in the skill only" (no enforced guardrail) |
| `(program, label)` keying | Multiple accounts per program for authz testing; lines up with `AuthSession` | Single account per program (can't prove IDOR/BOLA) |
| Portal provisions/stores/reads-inbox; agent drives the actual signup form | A generic "auto-fill any signup form" engine isn't feasible/safe to build blind | Building a universal form-filler |
