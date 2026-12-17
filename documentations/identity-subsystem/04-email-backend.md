---
title: "Disposable Email Backend (`app/services/mailclient.py`)"
tags:
  - Identity
  - Tooling
---

# Disposable Email Backend (`app/services/mailclient.py`)

The only genuinely new external dependency of the subsystem: a small client for a
free, no-API-key disposable-email service so an agent can receive verification
emails.

## Providers

```python
PROVIDERS = {"mailtm": "https://api.mail.tm", "mailgw": "https://api.mail.gw"}
DEFAULT_PROVIDER = "mailtm"
```

[mail.tm](https://docs.mail.tm/) and its twin **mail.gw** share one JSON REST API:
free, **no API key**, IP-rate-limited at **8 QPS**. One client covers both. Adding a
compatible backend is one line in `PROVIDERS` (see [10-upgrading.md](10-upgrading.md)).

Endpoints used (all we need):

| Call | Endpoint | Auth |
|---|---|---|
| List domains | `GET /domains` | none |
| Create mailbox | `POST /accounts` `{address,password}` | none |
| Get token | `POST /token` `{address,password}` | none → returns Bearer |
| List messages | `GET /messages` | Bearer |
| Read message | `GET /messages/{id}` | Bearer |

The client accepts both Hydra (`{"hydra:member":[...]}`) and bare-list responses
(`_members()`), since mail.tm has returned each across versions.

## Functions

### `provision(provider="mailtm", address=None, password=None) → dict`
`GET /domains` → pick the first active public domain → generate a random 12-char local
part + 20-char password → `POST /accounts` → `POST /token`. Returns
`{provider, address, password, account_id, token}`. Raises on network/API failure
(caller wraps → HTTP 502). A `422` from `/accounts` means the address was rejected —
retry with a different local part.

### `list_messages(provider, address, password, token=None, match=None, extract=False) → dict`
Fetches `/messages`. `match` filters by subject/from/intro substring (case-insensitive).
`extract=True` reads each full body via `get_message` and adds `codes`/`links`.
Returns `{provider, address, count, messages:[...]}`.

### `get_message(provider, message_id, address=None, password=None, token=None) → dict`
`GET /messages/{id}`. Returns `{id, from, subject, text, html[]}`.

### `extract_secrets(text) → {"codes":[...], "links":[...]}`
Pure/offline. Regexes:
- **Codes** (`_CODE_RE`): 4–8 digit runs, optionally hyphen/space grouped
  (`123-456` → `123456`). Rejects 2–3 digit noise like order `#99`.
- **Links** (`_LINK_RE`): any `http(s)://…` URL.

Both deduped, order preserved.

## Self-check

`app/services/mailclient.py` has an offline `__main__` self-check for the parser:

```bash
python -m app.services.mailclient
# → mailclient self-check OK
```

Asserts: `483920` extracted; `https://ex.com/verify?t=abc` extracted; `12-34-56` →
`123456`; `order #99` → no code; `PIN 4821` → `4821`.

## Operational notes

- **Network required** for `provision`/`list_messages`/`get_message` (outbound HTTPS to
  api.mail.tm / api.mail.gw). `extract_secrets` is offline.
- **Timeout** is 20s per request (`TIMEOUT`).
- **Token caching**: `provision` stores the bearer on the identity
  (`email_token_encrypted`); `list_messages` reuses it and re-mints on demand.
- **Privacy**: mail.tm stores mail in plaintext on their servers. Fine for throwaway
  target accounts; never route anything sensitive through it. See
  [07-security-and-tos.md](07-security-and-tos.md).
- **If a target blocks mail.tm/mail.gw domains** (some registration flows reject known
  disposable domains): switch provider (`mailgw`), or fall back to an
  operator-supplied account via `bb_add_identity` / an external temp-mail MCP. See
  [08-troubleshooting.md](08-troubleshooting.md).
