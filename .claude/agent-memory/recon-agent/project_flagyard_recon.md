---
name: project_flagyard_recon
description: Flagyard Platform (program_id=5) attack-surface shape — SPA + Keycloak + API host, staging/admin hosts gated behind Cloudflare Access
metadata:
  type: project
---

Flagyard Platform (bugbounty.sa program_id=313, bb-huge program_id=5,
`*.flagyard.com` wildcard in scope) recon baseline as of 2026-08-30.

- `flagyard.com` (apex, Netlify+Cloudflare, 200) is a React/Vite SPA — the
  full CTF-platform feature set (challenges, labs, teams, events, leaderboard,
  submissions, admin team/company management, user activate/suspend, team
  banning) lives in its JS bundles as calls to `api.flagyard.com`, not as
  server-rendered pages. See [[feedback_js_bundle_route_extraction]] for the
  technique that pulled 83 endpoint paths (51 with `{id}` params) out of
  `index-*.js` alone.
- Auth is Keycloak OIDC (`/silent-check-sso.html`, `/protocol/openid-connect/*`
  including a `registrations` self-signup endpoint). Realtime is SignalR
  (`api.flagyard.com/negotiate` + `/ws`), presumably for live
  leaderboard/scoreboard.
- `grafana.flagyard.com`, `stg.flagyard.com`, `data.flagyard.com` are all
  gated behind Cloudflare Access SSO (302 to `safcsp-prd.cloudflareaccess.com`)
  — genuinely not reachable anonymously, not a false-positive block page like
  [[feedback_cloudflare_ua]]. Don't waste time UA-spoofing these.
- `tuwaiq.flagyard.com` returns 401 via Netlify's own site-wide password
  protection (not app auth) — content behind it is unknown.
- `files.flagyard.com` is an Alibaba Cloud OSS bucket (403 on root, not
  listable) and is the storage backing the one existing finding (finding
  id=4, CWE-434 unrestricted upload, already `duplicate`). Fresh angles here
  (auth bypass on upload endpoint, object-key path traversal, content-type
  bypass) are still open since the exact original bug is claimed.
- `*.playat.flagyard.com` is the ephemeral per-challenge instance pattern —
  random hash-prefix subdomains for spawned CTF containers. All passively-
  discovered hashes (47 via CT logs/subfinder) are dead (NXDOMAIN/404) at
  rest; they only resolve while a real challenge session is active. Don't
  bother probing stale hashes from passive sources — spawn a live challenge
  during an active hunt session to get a real one.
- flagyard.com's apex domain has unrelated pre-reuse Wayback Machine history
  (an old osCommerce storefront with `conditions.php?osCsid=...` and
  SQLi/XSS-looking payloads baked into archived URLs) — this is prior-owner
  noise, not a live vector; the domain now serves an unrelated SPA. Don't
  chase `osCsid` or `conditions.php`.
- Full endpoint/asset/recon inventory is in the bb-huge portal (program_id=5)
  and mirrored under `programs/flagyard-platform/recon/` (subfinder output,
  httpx fingerprints, extracted JS route list, nuclei output).
