---
title: "Changelog / File Inventory"
tags:
  - Identity
  - Reference
---

# Changelog / File Inventory

Feature: **Identity subsystem — self-managed target accounts.** Built 2026-09-06
(bb-huge portal). ~1320 insertions across 20 files (excluding this documentation
folder and the regenerated graph).

## New files

| File | What |
|---|---|
| `app/mailclient.py` | Disposable-email client (mail.tm/mail.gw): `provision`, `list_messages`, `get_message`, `extract_secrets`; offline `__main__` self-check |
| `tests/test_identities.py` | 7 offline tests (gate, provision, multi-account, inbox extract, secret gating, lifecycle, brief) |
| `.opencode/agents/identity-manager.md` | The owner specialist agent |
| `.opencode/skills/bb-huge/references/identity-management.md` | Agent SOP |
| `memory/architecture/identity-subsystem.md` | Graph-indexed vault note |
| `.opencode/agent-memory/lead-orchestrator/feedback_self_register_accounts.md` | Lead behavioral memory |
| `documentations/identity-subsystem/*` | This documentation set |

## Changed files

| File | Change |
|---|---|
| `app/models.py` | `Identity` model; `IDENTITY_STATUSES`, `IDENTITY_PROVIDERS`; `Program.self_registration_allowed` + in `to_dict` |
| `app/migrations.py` | `MIGRATION_IDENTITIES = "20260906_identities"`: create `identities` table + unique `(program_id,label)` index + add `programs.self_registration_allowed` |
| `app/routes/api.py` | Identity CRUD + `provision` (gated) + `inbox`; `mailclient` import; `self_registration_allowed` in `PATCH /programs`; brief + config wiring |
| `app/routes/programs.py` | Web UI routes: toggle gate, provision, add, update, delete; detail() passes identities |
| `app/templates/programs/detail.html` | "Identities" tab (gate banner/toggle, provision + manual-add forms, per-account rows) |
| `mcp_server.py` | 7 tool defs + dispatch: `bb_provision_identity`, `bb_read_inbox`, `bb_add_identity`, `bb_list_identities`, `bb_get_identity`, `bb_update_identity`, `bb_delete_identity` |
| `.opencode/coordinators.json` | Added `identity-manager` |
| `.opencode/rules/orchestration.md` | New primary owner + ownership clause (provisioning/gate/handoff) |
| `.opencode/rules/operator-questions.md` | "Don't escalate for a self-serviceable account" clause |
| `.opencode/skills/bb-huge/SKILL.md` | "Identities — Self-Managed Target Accounts" tool section |
| `.opencode/skills/bb-huge/references/bb-multiagent-orchestration.md` | `auth-access` dispatch row |
| `.opencode/skills/bb-huge/references/tools-list.md` | Identity tools in master list |
| `.opencode/opencode.md` | "Test accounts (self-service)" working rule |
| `.opencode/agent-memory/lead-orchestrator/MEMORY.md` | Index line for the new memory |

## Data model / migration

- **Migration id:** `20260906_identities` (in `schema_migrations`). Additive,
  idempotent, auto-applied on `create_app` startup.
- **New table:** `identities` — one row per `(program_id, label)`.
- **New column:** `programs.self_registration_allowed BOOLEAN NOT NULL DEFAULT 0`.

## API surface added

- `GET/POST /programs/<id>/identities`
- `POST /programs/<id>/identities/provision` (gated)
- `GET/PATCH/DELETE /identities/<id>`
- `GET /identities/<id>/inbox`
- extended: `PATCH /programs/<id>`, `GET /programs/<id>/brief`, `GET /config`

## MCP tools added (7)

`bb_provision_identity`, `bb_read_inbox`, `bb_add_identity`, `bb_list_identities`,
`bb_get_identity`, `bb_update_identity`, `bb_delete_identity`.

## Dependencies

None added. Uses `requests` (already in `requirements.txt`).

## Known limitations (by design)

- Secrets stored **plaintext** at rest (matches the existing vault; not new debt from
  this feature). See [07-security-and-tos.md](07-security-and-tos.md) / [10-upgrading.md](10-upgrading.md).
- Portal provisions/stores/reads-inbox; the agent drives each target's actual signup
  form (no generic form-filler).
- SMS/phone + CAPTCHA are operator-escalated, not automated.
- Browser tool names in the agent frontmatter assume **browsermcp** (repo standard).
