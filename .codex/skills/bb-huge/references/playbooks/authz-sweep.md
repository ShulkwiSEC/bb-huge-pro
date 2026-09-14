# Playbook: authz-sweep

**Goal:** prove broken authentication/authorization across an authenticated surface using two
identities. **Owner:** lead dispatching identity + authz/auth/oauth hunters.

## Preconditions
- Two accounts with saved sessions (attacker + victim). If absent, dispatch `identity-manager`
  first (self-register disposable-email accounts, capture sessions with distinct labels). Other
  specialists consume sessions read-only by label (`bb_get_session`).

## Stages (parallel-safe, ≤3)
1. **access-control-hunter** — IDOR/BOLA/BFLA, priv-esc, tenant isolation. Tools: `katana` (map
   authed surface), `gf idor`, `ffuf` object-id sweep with attacker cookie, `arjun`. Verify by
   replaying attacker→victim object IDs across the two sessions.
2. **auth-hunter** — JWT (`jwt_tool -M at`, HMAC crack), session invalidation/fixation, password
   reset (host-header poisoning, token reuse), MFA/SAML. Prove ATO against the controlled 2nd account.
3. **oauth-sso-hunter** — if an OAuth/OIDC flow exists: redirect_uri/state/code-theft → ATO.

## Rules
- Read-only proof: never alter/destroy the victim's data; prove with the victim's data appearing in
  the attacker's response or a takeover of the account you control.
- Two-account discipline: the "victim" is always an account you own.

## Aggregation
Confirmed cross-user/ATO primitives → **confirm-and-report**. Bare header/theoretical issues → KILL
(validator). Priv-esc that needs a chain → `chain-builder`.

## Stop conditions
- All cross-user calls 401/403/404 consistently and tokens/sessions/reset all enforce correctly → no
  authz finding; record the negative and move on.
