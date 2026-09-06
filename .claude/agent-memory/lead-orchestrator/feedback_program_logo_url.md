---
name: feedback-program-logo-url
description: Program init must set a REAL self-hosted brand logo, not a favicon/expiring avatar
metadata:
  type: feedback
---

Every program created in the portal must have `logo_url` set to the REAL brand
logo, self-hosted — the user rejected Google-favicon placeholders.

- The bugbounty.sa `avatar` is a signed OSS URL that expires (~30 min) and 403s
  once stripped, so never store that URL. Download the bytes with a fresh
  `bbsa programs show <platform_id> --json` → `.avatar`.
- Several programs under one company share an IDENTICAL generic default avatar
  (compare md5). When it's the default, scrape the brand site instead
  (`og:image`, `apple-touch-icon`, `/assets/img/logo*.png`).
- Self-host under `app/static/logos/<slug>.<ext>` and set
  `logo_url=/static/logos/<slug>.<ext>` (Flask serves `/static/` same-origin,
  never expires). Favicon service is last-resort only.
- `bb_update_program` PATCH regenerates managed files — back up each workspace's
  `.bb-hunt-progress`/`.bb-hunt-progress.jsonl` and restore after. See
  [[portal-ops-url-and-gate]], [[tool-init-workspace-env]].

**Why:** user manually googled logos before; wants agent to fetch the real one.
**How to apply:** documented in `.claude/skills/bb-huge/SKILL.md` INIT Step 2
and `programs/CLAUDE.md`. CCC (ccc.net.sa headless API + geo-blocked portals)
could not be auto-resolved — such cases stay on the generic avatar until the
user supplies one.
