---
name: feedback-persist-auth-sessions
description: authenticated-testing forks must call bb_save_session after login or credentials/tokens evaporate between dispatches
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 33abdacf-8c77-4477-97e3-fb431424da73
  modified: 2026-08-30T11:22:22.788Z
---

When dispatching a fork/agent to do authenticated hunting (register + log in as a
test account), explicitly instruct it to call `bb_save_session` (portal) right
after obtaining a valid token/session, storing enough state (which identity,
which realm/client, cookie jar path if persisted to disk) for the next fork to
resume without re-registering.

**Why:** On Flagyard Platform (program_id=5), a fork registered test account
`bbhunt_fy_r1`, got a working Bearer token, and did baseline RBAC probes — but
never called `bb_save_session`. The next fork couldn't recover any way to
re-authenticate as that identity (password is correctly never persisted, and
no session record existed), forcing a full re-registration flow instead of
resuming with a fresh token.

**How to apply:** Add "call bb_save_session immediately after successful login,
before doing any further testing" as a standing instruction in every
authenticated-hunting fork prompt, not just this program.
