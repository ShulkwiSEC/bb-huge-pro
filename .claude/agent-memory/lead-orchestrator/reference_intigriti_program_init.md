---
name: reference-intigriti-program-init
description: Reusable playbook + gotchas for initializing an Intigriti program into the portal/workspace across all three harnesses.
metadata: 
  node_type: memory
  type: reference
  originSessionId: fe536cd4-e179-4d17-96a8-28c103812541
  modified: 2026-09-14T18:32:06.784Z
---

Onboarding an Intigriti program (operator gives `company/handle`, e.g. `randstad/bmc`)
is now a documented reusable procedure: `.claude/skills/bb-huge/references/intigriti-program-init.md`
(synced to `.codex/skills/bb-huge/references/`, read live by opencode). Linked from
SKILL.md SOP-1 "Intigriti Autofill Protocol" and `.claude/rules/intigriti.md`.
First real Intigriti init done 2026-09-14: BMC (prog 19) + Attentia VDP (prog 20).

Key gotchas the playbook encodes:
- `get_programs(limit=500)` overflows the tool-output limit and auto-saves to a file;
  grep the saved file for `"handle": "<handle>"` to get the program GUID.
- `get_program_details(guid)` returns `domains.content[]` AND `rulesOfEngagement.content`
  INLINE — no separate `get_program_domains`/`version_id` call (the old SKILL.md
  protocol was wrong about this).
- `bb_create_program` has no `logo_url` param; set the self-hosted logo via
  `bb_update_program` AFTER create but BEFORE `bb-init-workspace.py` (a program
  workspace updates preserve `PROGRESS.md` — see [[portal-ops-url-and-gate]]).
- Intigriti has no bbsa avatar → scrape brand og:image/apple-touch-icon, else
  Google favicon fallback; self-host under `app/static/logos/`. See [[feedback-program-logo-url]].
- `bb-init-workspace.py` needs `BB_HUGE_URL=:5500` + `DEV_KEY` in env (defaults to
  :5000 and 404s). See [[tool-init-workspace-env]].
- Automated-scanner rule in RoE is a HARD manual-only constraint (BMC rejects
  scanner submissions). Capture it in notes + context.
- No "my submissions" MCP tool for Intigriti → skip the bugbounty.sa-style
  report-import step.

To add another platform: copy the playbook's shape into
`references/<platform>-program-init.md` and link from SKILL.md + `rules/<platform>.md`.
Canonical edits live in `.claude/`; run `python scripts/sync_harness.py` then
`tests/test_harness_parity.py` to propagate to codex/opencode.
