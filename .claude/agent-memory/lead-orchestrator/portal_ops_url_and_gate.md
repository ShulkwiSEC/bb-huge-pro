---
name: portal-ops-url-and-gate
description: bb-huge portal runs on :5500 (not 5000); workspace refresh preserves Current Work State
metadata:
  type: reference
---

The bb-huge Flask portal listens on **http://127.0.0.1:5500** (`BB_HUGE_URL` in `.env`
and `.mcp.json`), NOT the Flask default :5000 — on this box :5000 is a different app
(oh-my-ctf-web). DEV_KEY = value of `DEV_KEY=` in repo-root `.env`; send as `X-Dev-Key`.

**Self-registration gate:** REMOVED 2026-09-11. Self-registration is always available
— there is no `self_registration_allowed` flag to flip anymore. See
[[feedback-self-register-accounts]].

**Workspace state:** `ensure_program_workspace` creates `PROGRESS.md` when absent and preserves
existing edits during program updates. Structured project state belongs in Portal; reusable knowledge
belongs in Memory.
