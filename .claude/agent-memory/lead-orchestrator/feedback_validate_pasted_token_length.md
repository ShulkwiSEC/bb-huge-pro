---
name: feedback-validate-pasted-token-length
description: Operator-pasted Bearer tokens can arrive truncated — validate JWT signature length before trusting a 401
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 97851ab8-5a66-485a-8846-0bc9248efd97
  modified: 2026-09-10T21:49:56.630Z
---

When an operator supplies a Bearer/JWT via the Inbox (or chat), the paste can be
**truncated** even though the portal `answer` column is unlimited (`db.Text`).
A truncated token decodes fine (header+payload are early) and can be time-valid,
so it looks usable — but every API call returns 401 and you waste time chasing
transport/audience/provisioning theories.

**Why:** copy-paste of a ~1000-char token often clips the tail; the signature is
last, so a clipped token has a short signature.

**How to apply:** before trusting a supplied JWT, check segment lengths.
RS256/RSA-2048 signature ≈ 342 base64url chars (256 bytes). If the 3rd segment
is materially shorter (e.g. 258 → 193 bytes, not even a valid RSA size), it is
truncated — stop and ask for a clean re-supply via a paste-safe channel (drop it
in a local file like `/tmp/fy_token.txt`), don't debug the 401.
Quick check: `len(tok.split('.')[2])` and decode payload `exp` for liveness.
Extract robustly: take everything after `Bearer `, strip quotes AND all
whitespace (a wrapped paste can have internal newlines).

Also: api.flagyard.com REST auth = `Authorization: Bearer <keycloak access_token>`
(confirmed from the SPA axios interceptor); the token/refresh endpoint is on
out-of-scope sso.tuwaiq.edu.sa, so tokens can't be refreshed agent-side — a full
browser session export is needed for renewable access.
Related: [[reference_scope_guard_markdown_failclosed]], [[project_flagyard_tuwaiq_shared_auth]].
