---
name: bb-huge-portal-port
description: bb-huge portal API in this environment is on :5500, not the documented default :5000 — port 5000 is a different app
metadata:
  type: reference
---

The bb-huge Flask portal's REST API is reachable at `http://127.0.0.1:5500/api/v1/...`
in this environment (matches `BB_HUGE_URL` in `/data/Work/bb-huge/.env` and
`programs/<slug>/.mcp.json`), NOT the `:5000` default documented in the repo's
own CLAUDE.md / `mcp_server.py` docstrings.

**Why:** Port 5000 in this environment is occupied by an unrelated app called
`oh-my-ctf-web` (a "Cases" UI, process name `oh-my-ctf-web`). It also answers
`GET /` with `200 OK`, so a bare liveness check on 5000 is misleadingly
green — only `/api/v1/programs` (404 on :5000, 200 with JSON on :5500)
distinguishes them.

**How to apply:** Before any direct REST call (curl/requests) to the bb-huge
API from a recon/report/validator agent, read `BB_HUGE_URL` out of
`programs/<slug>/.mcp.json` or `.env` rather than assuming :5000 — do not
hardcode the port. Verify with `curl -s $BB_HUGE_URL/api/v1/programs -H "X-Dev-Key: $DEV_KEY"`
and confirm you get a JSON array back, not HTML/404.
