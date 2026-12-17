---
title: "Identity Subsystem — Documentation"
tags:
  - Identity
  - Architecture
---

# Identity Subsystem — Documentation

Self-managed target accounts for bb-huge: let an agent **self-register, log in, and
maintain authenticated access** on a bug bounty target instead of stopping to ask
the operator for an account.

> Built 2026-09-06. Covers the disposable-email backend, the `Identity` data model,
> the REST API, the MCP tools, the `identity-manager` specialist agent, the portal
> UI, and the skill/rule/context wiring.

## Why it exists

The recurring stall: a target's interesting surface is behind login, no account is
stored, so the agent halts and asks the operator. That blocks IDOR/BOLA/privilege-
escalation-class bugs (which need one or more authenticated accounts) behind a human
round-trip. This subsystem removes the stall while keeping a hard guardrail for the
legal/ToS question of *whether* creating accounts on a given target is allowed.

## The one-paragraph model

An **Identity** is one account **on a target**: a disposable email + inbox access +
the target login secret + a lifecycle status, scoped to `(program, label)`. Many per
program via distinct labels (`attacker`, `victim`, `admin`) — exactly what an
authorization bug needs. The captured cookie session lives in the existing
`AuthSession` table under the same label; reusable API keys stay in `Credential`.
This table owns the account itself.

Lifecycle: `email_ready → registered → verified → active → (expired | burned)`.

## Read in this order

| Doc | For |
|---|---|
| [01-architecture.md](01-architecture.md) | Data model, components, request/data flow, design decisions |
| [02-api-reference.md](02-api-reference.md) | Every REST endpoint (request/response) |
| [03-mcp-tools.md](03-mcp-tools.md) | Every MCP tool (schema + example) |
| [04-email-backend.md](04-email-backend.md) | `mailclient.py`, mail.tm/mail.gw, OTP/link extraction, adding a provider |
| [05-agent-and-orchestration.md](05-agent-and-orchestration.md) | The `identity-manager` agent, ownership rules, handoff, skill/context wiring |
| [06-workflows.md](06-workflows.md) | Lifecycle, registration SOP, multi-account, UI usage |
| [07-security-and-tos.md](07-security-and-tos.md) | The gate, secrets handling, plaintext caveat, scope/ToS |
| [08-troubleshooting.md](08-troubleshooting.md) | Symptoms → causes → fixes |
| [09-evaluation.md](09-evaluation.md) | Tests, acceptance criteria, manual verification commands |
| [10-upgrading.md](10-upgrading.md) | Extension points: new provider, new fields, real encryption |
| [CHANGELOG.md](CHANGELOG.md) | Exact inventory of every file added/changed |

## 60-second quickstart

```bash
# 1. Portal running
python run.py                       # serves :5000

# 2. Enable the gate for a program (operator decision — off by default)
curl -X PATCH localhost:5000/api/v1/programs/1 \
  -H "X-Dev-Key: $DEV_KEY" -H 'Content-Type: application/json' \
  -d '{"self_registration_allowed": true}'

# 3. Provision a disposable account (needs outbound network to mail.tm)
curl -X POST localhost:5000/api/v1/programs/1/identities/provision \
  -H "X-Dev-Key: $DEV_KEY" -H 'Content-Type: application/json' \
  -d '{"label":"attacker"}'
#   → { "email_address": "abc..@..tm", "status": "email_ready", ... }

# 4. After signing up on the target, read the inbox for the OTP/link
curl "localhost:5000/api/v1/identities/1/inbox?extract=1" -H "X-Dev-Key: $DEV_KEY"
```

From an agent, the same flow is `bb_provision_identity` → `bb_read_inbox` →
`bb_update_identity` → `bb_save_session`. See [06-workflows.md](06-workflows.md).

## Component map (files)

```
app/services/mailclient.py                 disposable-email client (mail.tm / mail.gw)
app/models.py                     Identity model, IDENTITY_STATUSES/PROVIDERS, Program.self_registration_allowed
app/migrations.py                 _migration_identities (table + program flag)
app/routes/api.py                 REST endpoints + brief/config wiring
app/routes/programs.py            web UI routes (provision/add/update/delete/toggle)
app/templates/programs/detail.html  "Identities" tab
mcp_server.py                     7 MCP tools + dispatch
tests/test_identities.py          test suite (offline)
.opencode/agents/identity-manager.md          owner specialist agent
.opencode/skills/bb-huge/references/identity-management.md  agent SOP
.opencode/rules/{orchestration,operator-questions}.md      ownership + escalation rules
memory/architecture/identity-subsystem.md   vault note
```
