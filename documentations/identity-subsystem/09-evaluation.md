---
title: "Evaluation & Verification"
tags:
  - Identity
  - Evaluation
  - Practice Lab
---

# Evaluation & Verification

How to confirm the subsystem works, and the acceptance criteria to evaluate it
against.

## Automated tests

`tests/test_identities.py` — 7 tests, fully **offline** (the mail.tm network is stubbed
on `app.services.mailclient`). Follows the repo pattern (fresh `create_app` + tempdir per test).

```bash
python -m unittest tests.test_identities -v      # this suite
python -m unittest tests.test_api tests.test_identities   # full regression
```

| Test | Asserts |
|---|---|
| `test_gate_blocks_provision_by_default` | provision → 403 with `gate` when flag off |
| `test_provision_and_multiple_identities_per_program` | provision → 201; dup label → 409; second label (victim) → 201; list shows 2 |
| `test_inbox_extracts_otp` | `inbox?extract=1` returns the OTP in `codes` |
| `test_secret_gating_and_lifecycle` | list omits `login_secret`; single-get returns it; status advances |
| `test_invalid_status_rejected` | PATCH bad status → 400 |
| `test_manual_add_identity_not_gated` | `POST /identities` works with gate off |
| `test_brief_surfaces_identities_and_gate` | brief exposes `self_registration_allowed` + `identities[]` + count |

Parser self-check (offline): `python -m app.services.mailclient` → `mailclient self-check OK`.

## Acceptance criteria (evaluation checklist)

Functional:
- [ ] Gate off by default; provision blocked (403) until enabled.
- [ ] Enabling via UI toggle and via `PATCH /programs` both work.
- [ ] Provision mints a real disposable address (with network) and stores it.
- [ ] Multiple identities per program via distinct labels; dup label rejected.
- [ ] Inbox read returns messages; `extract=1` pulls OTP codes + magic links.
- [ ] Secrets hidden in list, present in single-get/provision.
- [ ] Lifecycle status advances and is validated.
- [ ] Program brief + config expose the feature and the gate.
- [ ] Existing test suite still green (no regression).

Integration / behavioral:
- [ ] `bb_*` MCP tools present and routed (all 7).
- [ ] `identity-manager` agent registered in `coordinators.json` and listed as an
      orchestration owner.
- [ ] An agent, given a login-gated target with the gate on, self-registers instead
      of asking the operator.
- [ ] With the gate off, the agent escalates once and continues other work.
- [ ] SMS/CAPTCHA produce a blocker, not a forced attempt.
- [ ] No secret appears in notes/handoffs/Inbox messages.

## Manual smoke (with a running portal, no live email needed for most)

```bash
export DEV_KEY=... ; H="-H X-Dev-Key:$DEV_KEY -H Content-Type:application/json"
# feature flag
curl -s localhost:5000/api/v1/config $H | python -m json.tool | grep identity_vault
# gate off → 403
curl -s -o /dev/null -w '%{http_code}\n' -X POST \
  localhost:5000/api/v1/programs/1/identities/provision $H -d '{"label":"t"}'   # 403
# enable, then manual add (no network), list, brief
curl -s -X PATCH localhost:5000/api/v1/programs/1 $H -d '{"self_registration_allowed":true}' >/dev/null
curl -s -X POST localhost:5000/api/v1/programs/1/identities $H \
  -d '{"label":"given","email_provider":"manual","login_secret":"x","status":"active"}' | python -m json.tool
curl -s localhost:5000/api/v1/programs/1/identities $H | python -m json.tool
curl -s localhost:5000/api/v1/programs/1/brief $H | python -m json.tool | grep -A2 self_registration
```
Live provision needs outbound HTTPS to api.mail.tm (see [04-email-backend.md](04-email-backend.md)).

## Static / wiring checks

```bash
# every touched file compiles
python -m py_compile app/services/mailclient.py app/models.py app/migrations.py \
  app/routes/api.py app/routes/programs.py mcp_server.py
# all 7 MCP tools have a dispatch handler
python - <<'PY'
import re; s=open("mcp_server.py").read()
d=set(re.findall(r'name == "(bb_\w+)"', s))
need=["bb_provision_identity","bb_add_identity","bb_list_identities","bb_get_identity",
      "bb_read_inbox","bb_update_identity","bb_delete_identity"]
print("missing:", [n for n in need if n not in d] or "none")
PY
# coordinators.json valid + agent present
python -c "import json;json.load(open('.opencode/coordinators.json'))"
test -f .opencode/agents/identity-manager.md && echo agent-ok
# graph retrieval
graphify query "self register disposable email identity-manager" --graph graphify-out/graph.json | grep -i identity | head
```

## Migration verification

```bash
sqlite3 <db> "SELECT version FROM schema_migrations WHERE version='20260906_identities';"
sqlite3 <db> ".schema identities"
sqlite3 <db> "PRAGMA table_info(programs);" | grep self_registration_allowed
```
