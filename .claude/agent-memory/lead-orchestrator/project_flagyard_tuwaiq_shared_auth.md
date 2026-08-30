---
name: project-flagyard-tuwaiq-shared-auth
description: "Flagyard Platform (program 5) and Tuwaiq Academy (program 4) share Tuwaiq's Keycloak identity infra; curl-based registration there is currently unreliable"
metadata: 
  node_type: memory
  type: project
  originSessionId: 33abdacf-8c77-4477-97e3-fb431424da73
  modified: 2026-08-30T11:57:01.074Z
---

Flagyard Platform (bb-huge program_id=5) authenticates entirely through
Tuwaiq Academy's central identity provider, not its own auth: login is
`sso.tuwaiq.edu.sa` (Keycloak, realm `main`, client_id `flagyard`), and
self-registration for a flagyard.com test account resolves through the same
host's `/protocol/openid-connect/registrations` endpoint (client_id
`flagyard`) — `register.tuwaiq.edu.sa` is just an SPA shell that redirects
there, it has no separate backend of its own worth testing.

Tuwaiq Academy is a separate sibling bb-huge program (program_id=4,
`programs/tuwaiq-academy/`, scope: apex `tuwaiq.edu.sa` only, no subdomain
wildcard per its scope.yaml). Its identity portal (register.tuwaiq.edu.sa)
is actually Tuwaiq's org-wide "Unified Login," spanning
absher/assessment/coderhub/core-api/portal/profile/satr.tuwaiq.edu.sa — a
new account there is a Tuwaiq-wide identity, not a disposable per-app one.

**Why this matters:** as of 2026-08-30, curl-based self-registration against
that Keycloak endpoint failed 3/3 times (independent sessions, different
usernames, different email domains) with a bogus "username already taken"
error that echoed an unrelated real username instead of the submitted one.
Logged as bb-huge hypothesis id=6/7 under **program_id=4** (correct scope —
it's the shared identity host, not flagyard-specific). Two live theories,
undistinguished: a real shared-state backend bug (CWE-668), or deliberate
anti-automation deception targeting non-browser traffic. See
`.bb-hunt-progress` in both `programs/flagyard-platform/` and
`programs/tuwaiq-academy/` for full repro detail.

**How to apply:** Before starting any authenticated-testing session on
Flagyard Platform, check whether a working test account/session already
exists (`bb_list_credentials`/`bb_list_sessions`, program_id=5) rather than
re-attempting curl-based registration, which was unreliable. If a fresh
account is still needed, try a real browser session (claude-in-chrome) first
— that would also resolve which of the two theories above is correct. Any
finding discovered on `sso.tuwaiq.edu.sa`/`register.tuwaiq.edu.sa` while
doing Flagyard work belongs to program_id=4, not 5 — cross-file it, don't
let it sit misfiled under the wrong program. See also
[[feedback_persist_auth_sessions]] and [[feedback_recon_agent_scan_intensity]].
