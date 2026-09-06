---
name: tuwaiq-keycloak-auth-flow
description: How to self-register + capture a reusable session on Tuwaiq Keycloak programs (CoderHub, Flagyard) — the full flow is curl-drivable; corrects the old "curl unreliable" note.
metadata:
  type: reference
---

Tuwaiq Academy programs (CoderHub prog 2, Flagyard prog 5) authenticate via one
Keycloak: `https://sso.tuwaiq.edu.sa/auth`, realm=`main`, client=`coderhub`
(public, PKCE optional). The whole signup→verify→token flow is **fully
curl-drivable** — the earlier "curl registration on this Keycloak is unreliable"
belief was wrong; it just needs the cookie jar + form action carried correctly.

Working flow (one cookie jar throughout):
1. GET `/realms/main/protocol/openid-connect/registrations?client_id=coderhub&response_type=code&scope=openid&redirect_uri=https://coderhub.tuwaiq.edu.sa` → server-rendered HTML form (no CAPTCHA). Fields: username, password, password-confirm, email, firstName, lastName, preferred_language, locale. Scrape the `action=` URL (single-use session_code).
2. POST those fields to the action URL (same jar) → 302 back to the app with `?code=...`. Account is created immediately; email verification is NOT forced at signup.
3. Trigger verification: GET `/realms/main/protocol/openid-connect/auth?...&kc_action=VERIFY_EMAIL` (same jar, follow to the required-action page). That page renders a resend link; hitting it sends the mail. Email arrives from `noreply@tuwaiq.edu.sa` (subject is Arabic) with an `action-token?key=...` link.
4. GET the action-token link (same jar) → 302 to `login-actions/required-action`; GET that → `kc_action_status=success` and a fresh `?code=...`.
5. Exchange code at `/protocol/openid-connect/token` (grant_type=authorization_code, client_id=coderhub, redirect_uri exactly `https://coderhub.tuwaiq.edu.sa`).

Only scope granted to the `coderhub` client is `openid email` — requesting
`profile` returns `invalid_scope`. **Direct Access Grants (ROPC) are ENABLED**:
`grant_type=password&client_id=coderhub&scope=openid` mints tokens from
username+password directly, so store the password and any consumer can refresh
without redoing the browser dance. Access token ~1h, refresh ~90d.

Backend `api.coderhub.sa` (in scope) consumes the **access_token** as
`Authorization: Bearer` (id_token → "invalid token"). A plain self-registered
user works on `/overview`, `/challenge/my-stats`, `/activity/my-private/exists`
(200) but gets `401 {"detail":"insufficient permission"}` on `/workspace` and
`/feature-flags` — those are privileged/org features. User provisioning
(`/user/f/register`) and the permission store (`/permissions`) live on
`core-api.tuwaiq.edu.sa` (base var `c` in the SPA bundle), which is out of scope
for CoderHub. See [[coderhub-workspace-requires-privilege]].
