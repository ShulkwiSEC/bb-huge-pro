---
name: feedback-self-register-accounts
description: "Don't stop to ask the operator for a target login — self-register via the identity subsystem."
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 5d0e4eff-ed71-4799-98ec-22545a9b8478
  modified: 2026-09-06T07:53:37.794Z
---

When a target needs an account and none is stored, self-register instead of
blocking on the operator. The portal has an identity subsystem (built 2026-09-06):
`bb_provision_identity` mints a disposable email, drive signup, `bb_read_inbox`
pulls the OTP/magic link, `bb_update_identity` stores the secret, `bb_save_session`
captures the cookie session under the same label.

**Why:** the recurring stall the operator flagged was agents halting to ask for
accounts. This makes account acquisition self-service.

**How to apply:** dispatch the `identity-manager` specialist for an `auth-access`
item — it owns provisioning/registration/login/session-capture and hands back the
label(s). Gated by the program's `self_registration_allowed` flag (in the brief,
default off — creating accounts can violate ToS/scope). Off → the lead asks once via
`bb_ask_operator`, records the ID, continues other work; identity-manager never
flips the gate. Provision multiple accounts per program with distinct labels
(attacker/victim/admin) for authz bugs. Only SMS/phone + CAPTCHA still need a human.
See [[identity-subsystem]] and `.claude/skills/bb-huge/references/identity-management.md`.
