---
name: reference-api-v1-not-session-authed
description: /api/v1/* only accepts X-Dev-Key header/query, never the session cookie — browser fetch() must go through a UI-blueprint twin route, not straight to the REST API.
metadata:
  type: reference
---

`api_key_required` in `app/routes/api.py` checks only `X-Dev-Key` header or
`?dev_key=` — it does not fall back to the Flask session cookie. Every
existing browser `fetch()` in `programs/detail.html` (webhook inspector,
pipeline state polling, scripts status) therefore targets a `programs.py`
(or `findings.py`) UI route decorated with `login_required`, never
`/api/v1/...` directly.

**How to apply:** when a new agent-facing `/api/v1/...` endpoint needs a
browser trigger, do not fetch it from JS directly (that either 401s or forces
hardcoding `DEV_KEY` client-side, which is a secret leak). Add a small
session-authed twin route in the UI blueprint that imports and calls the same
underlying module/query the API route uses (e.g. both call
`app/cve_lookup.py:lookup_cves`), so the data path stays single-sourced —
only the auth gate differs. See `programs.recon_cve_lookup` (added alongside
commit 0eed822) as the pattern to copy.
