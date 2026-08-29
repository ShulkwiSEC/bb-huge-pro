---
name: project-coderhub-recon
description: CoderHub (bugbounty.sa program_id=2) — in-scope asset is a static SPA shell; real backend is off-scope
metadata:
  type: project
---

`coderhub.tuwaiq.edu.sa` (the only in-scope asset, program_id=2) is a
build-time-configured Angular SPA (Nx workspace) served statically via
Netlify, fronted by Cloudflare. It has no server-side application code of its
own — every unmapped path (`.git/config`, `.env`, `nginx.conf`, `_redirects`,
`.well-known/security.txt`, `.well-known/openid-configuration`, source map
URLs, etc.) returns HTTP 200 with the same `index.html` SPA-fallback body, not
real content, so none of those are actual exposures.

The app's own bundled config (`NX_PUBLIC_*` vars, grep `main.*.js`) reveals
where the real logic lives, none of which is in scope:
- `NX_PUBLIC_CODERHUB_BACKEND_URL=https://api.coderhub.sa` — different apex
  domain entirely, not on the program's asset list at all.
- `NX_PUBLIC_SAFCSP_USERS_SERVICES_LINK=https://core-api.tuwaiq.edu.sa` —
  sibling subdomain, no wildcard granted.
- Auth: Keycloak at `https://sso.tuwaiq.edu.sa/auth`, realm `main`, clientId
  `coderhub`.

**Why this matters:** the program's flagged focus areas (auth/session flaws,
IDOR on challenge/submission access, challenge-grading code execution) all
depend on logic that this single in-scope host never executes — it just
renders client routes (`/challenges/{id}/view`, `/activities/{id}/view`,
`/articles/{id}/view`, plus a `?language=` param) that fetch data from the
out-of-scope hosts above. See [[feedback_katana_scope_lock]] and
[[feedback_cloudflare_ua]] for the tooling gotchas hit while confirming this.

**How to apply:** Before doing further active work on this program, check
whether inbox message `4f2a2183c90440a6bf8f880db8a544de` (asking whether to
request scope expansion to `api.coderhub.sa`/`core-api.tuwaiq.edu.sa`) has
been answered — that answer determines whether there's any meaningful IDOR/
auth/business-logic surface to test at all, or whether this program stays
frontend-config/static-asset-exposure-only. Portal records: recon entries
(13), endpoints (12), observation id 7, all under program_id=2.
