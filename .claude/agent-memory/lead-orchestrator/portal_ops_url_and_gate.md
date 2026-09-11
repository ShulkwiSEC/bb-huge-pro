---
name: portal-ops-url-and-gate
description: bb-huge portal runs on :5500 (not 5000); program PATCH clobbers continuity files
metadata:
  type: reference
---

The bb-huge Flask portal listens on **http://127.0.0.1:5500** (`BB_HUGE_URL` in `.env`
and `.mcp.json`), NOT the Flask default :5000 — on this box :5000 is a different app
(oh-my-ctf-web). DEV_KEY = value of `DEV_KEY=` in repo-root `.env`; send as `X-Dev-Key`.

**Self-registration gate:** REMOVED 2026-09-11. Self-registration is always available
— there is no `self_registration_allowed` flag to flip anymore. See
[[feedback-self-register-accounts]].

**Gotcha:** PATCH `/programs/<id>` (and `bb_update_program`) runs
`ensure_program_workspace`, which REGENERATES managed workspace files — it clobbered
`.bb-hunt-progress`/`.jsonl` in this session. **Back them up before any program update**
(`cp .bb-hunt-progress /tmp/…`) and restore after.
