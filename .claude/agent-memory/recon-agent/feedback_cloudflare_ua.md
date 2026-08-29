---
name: feedback-cloudflare-default-ua-403
description: default curl/tool user-agent strings get a Cloudflare 403 challenge page even on legitimate GETs
metadata:
  type: feedback
---

A bare `curl` (no `-A`) or a tool's default User-Agent can get a Cloudflare
403 "Attention Required" challenge page from a Cloudflare-fronted origin, even
for a plain unauthenticated GET of the homepage — this looks like a WAF block
but is really just Cloudflare's bot-heuristic on generic/missing UA strings.

**Why:** Hit this immediately on [[project_coderhub_recon]] — first curl to
`coderhub.tuwaiq.edu.sa/` returned HTTP 403 with a Cloudflare block page;
retrying the identical request with a normal desktop Chrome UA string returned
200 with the real site. Cost a dead end that looked like an active block.

**How to apply:** When a Cloudflare-fronted (or similar CDN/WAF) target
returns 403 with a "Sorry, you have been blocked" / "Attention Required"
Cloudflare page, don't treat it as a real access-control finding — retry once
with a standard browser User-Agent header before concluding the host is
blocking recon. Set that UA on every tool in the pipeline (curl, katana,
nuclei -H) for that target rather than re-discovering this per tool.
