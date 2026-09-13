---
name: tool-init-workspace-env
description: bb-init-workspace.py needs BB_HUGE_URL/DEV_KEY env or it hits :5000 and 404s
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 7be9b693-a83d-42c8-afe2-89c8030ea9ea
  modified: 2026-09-13T11:37:48.471Z
---

FIXED 2026-09-13: all bb-huge CLI helpers (bb.py, bb-init-workspace.py,
bb-dump-attachments.py, bb-import-*.py) now auto-load the project-root `.env` via
the shared stdlib loader `.claude/skills/bb-huge/scripts/_bbenv.py`, and default
`BB_HUGE_URL` to **:5500**. So a subprocess no longer needs env vars passed in —
`.env` is picked up automatically. Real env vars still win (an exported
`BB_HUGE_URL`/`DEV_KEY` overrides `.env`), so the operator's `~/.zshrc` setup
keeps working. See [[portal-ops-url-and-gate]] and [[project-workspace-sync-cli]].

**Why:** manual env passing cost a failed init pass when batch-shipping programs;
non-dev users couldn't run the CLI at all without knowing to export the vars.
**How to apply:** just run the helper; if it can't reach the portal, check that
project-root `.env` has `DEV_KEY` and `BB_HUGE_URL`.
