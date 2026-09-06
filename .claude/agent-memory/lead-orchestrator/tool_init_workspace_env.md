---
name: tool-init-workspace-env
description: bb-init-workspace.py needs BB_HUGE_URL/DEV_KEY env or it hits :5000 and 404s
metadata:
  type: feedback
---

`bb-init-workspace.py <program_id>` fetches the program over REST and defaults
`BB_HUGE_URL` to `http://127.0.0.1:5000` — but the portal runs on **:5500**
(:5000 is `oh-my-ctf-web`, which returns 404). When invoking it from a script
or subprocess, pass `env BB_HUGE_URL=http://127.0.0.1:5500 DEV_KEY=<key>` or it
exits rc=1 with `HTTPError 404`. The shell `.env` values aren't exported by
default. See [[portal-ops-url-and-gate]].

**Why:** cost a failed init pass when batch-shipping 12 bugbounty.sa programs.
**How to apply:** always set BB_HUGE_URL/DEV_KEY in the subprocess env for any
bb-huge CLI helper (bb.py, bb-init-workspace.py, bb-dump-attachments.py).
