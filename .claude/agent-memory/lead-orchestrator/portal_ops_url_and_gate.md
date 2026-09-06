---
name: portal-ops-url-and-gate
description: bb-huge portal runs on :5500 (not 5000); how to flip self_registration_allowed and that program PATCH clobbers continuity
metadata:
  type: reference
---

The bb-huge Flask portal listens on **http://127.0.0.1:5500** (`BB_HUGE_URL` in `.env`
and `.mcp.json`), NOT the Flask default :5000 — on this box :5000 is a different app
(oh-my-ctf-web). DEV_KEY = value of `DEV_KEY=` in repo-root `.env`; send as `X-Dev-Key`.

**Flipping `self_registration_allowed`:** no MCP tool exposes it (`bb_update_program`
omits the field). Use the REST API directly:
`curl -X PATCH http://127.0.0.1:5500/api/v1/programs/<id> -H "X-Dev-Key: <key>" -d '{"self_registration_allowed": true}'`.
The identity-manager is gated on this flag; the lead flips it after operator approval
(gate is off by default — creating target accounts can breach ToS). See [[feedback-self-register-accounts]].

**Gotcha:** PATCH `/programs/<id>` (and `bb_update_program`) runs
`ensure_program_workspace`, which REGENERATES managed workspace files — it clobbered
`.bb-hunt-progress`/`.jsonl` in this session. **Back them up before any program update**
(`cp .bb-hunt-progress /tmp/…`) and restore after.
