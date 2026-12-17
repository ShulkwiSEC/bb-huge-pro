---
title: "Upgrading & Extending"
tags:
  - Identity
  - Operations
---

# Upgrading & Extending

Extension points, ordered by how likely you'll need them. Every schema change goes
through `app/migrations.py` (additive, idempotent, auto-run in `create_app`) — never
rely on `db.create_all()` to alter an existing table.

## Add a disposable-email provider

If the new backend speaks the mail.tm API shape (Hydra or bare-list):
1. `app/services/mailclient.py` → add to `PROVIDERS = {..., "newname": "https://api..."}`.
2. Add `"newname"` to `IDENTITY_PROVIDERS` (`app/models.py`) and to the
   `email_provider` enums in `mcp_server.py` (tool schemas) + the UI `<select>`.
3. Done — `provision`/`list_messages` are provider-agnostic.

If it speaks a **different** API: add a small adapter in `mailclient.py` behind the
same `provision`/`list_messages`/`get_message` signatures, dispatched by provider.
Keep `extract_secrets` shared.

## Wire an external temp-mail MCP instead of the built-in client

For targets that blocklist mail.tm domains, or if you prefer a managed inbox:
- Keep the `Identity` record as the source of truth; set `email_provider` to a new
  value (e.g. `"agentmail"`), store its inbox id in `email_address`/token fields.
- Route `identity_inbox` to call that MCP/service instead of `mailclient`. Trade-off:
  target verification emails now egress to a third party (see
  [07-security-and-tos.md](07-security-and-tos.md)).

## Add a field to `Identity`

1. Add the column to `class Identity` (`app/models.py`) and to `to_dict` (decide
   secret vs metadata).
2. New migration in `app/migrations.py`:
   ```python
   MIGRATION_IDENTITY_XYZ = "20261101_identity_xyz"
   # register in _migrations(), then:
   def _migration_identity_xyz(conn):
       inspector = inspect(conn); cols = {c["name"] for c in inspector.get_columns("identities")}
       _add_column_if_missing(conn, cols, "xyz", "ALTER TABLE identities ADD COLUMN xyz TEXT")
   ```
3. Surface it: `_apply_identity_fields` + `_identity_from_data` (api.py), the MCP tool
   schemas (mcp_server.py), and the UI if human-editable.

## Add real at-rest encryption (whole vault)

Today `Credential`/`AuthSession`/`Identity` store plaintext. To fix properly, do it
for the vault as a whole, not one table:
1. Add a Fernet key (derive from `SECRET_KEY` or a dedicated `VAULT_KEY` env var).
2. Encrypt on write / decrypt on read in the model layer (a shared helper), keeping
   the `*_encrypted` column names (now accurate).
3. One-time migration to encrypt existing rows.
4. Update the `SKILL.md` "Fernet" claim to match reality (it currently overstates).
This is a security upgrade with migration risk — plan/test it as its own change.

## Add a lifecycle status

Extend `IDENTITY_STATUSES` (`app/models.py`) — validation (`_validate_from_data`) and
the UI dropdown read it automatically. Update the lifecycle docs here + in
`references/identity-management.md`.

## Change the OTP/link extraction

`extract_secrets` in `app/services/mailclient.py` (`_CODE_RE`, `_LINK_RE`). If you widen it
(e.g. alphanumeric codes), update the `__main__` self-check asserts so the parser
stays covered.

## Give another agent identity awareness

Non-owner specialists **consume** accounts; they shouldn't provision. If a specialist
with bb-huge MCP tools needs to read an account, add `bb_get_identity` /
`bb_list_identities` (read-only) to its frontmatter — never the provision/mutate
tools. The write path stays with `identity-manager` (see
[05-agent-and-orchestration.md](05-agent-and-orchestration.md)).

## After any change

```bash
python -m unittest tests.test_api tests.test_identities   # keep green
python -m app.services.mailclient                                  # parser self-check
memory/rebuild.sh                                         # if you touched docs/notes/skills
```
Update the relevant doc in this folder + the `memory/architecture/identity-subsystem.md`
note, then rebuild the graph.
