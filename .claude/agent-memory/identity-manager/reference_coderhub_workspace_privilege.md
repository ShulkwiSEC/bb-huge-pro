---
name: coderhub-workspace-requires-privilege
description: CoderHub api.coderhub.sa /workspace* needs a privileged permission not granted to self-registered users — relevant to the IDOR/BOLA observation #14.
metadata:
  type: reference
---

CoderHub (prog 2) observation #14 targets IDOR on
`api.coderhub.sa/workspace/{id}/group/{gid}/user/{uid}`. Reality check from
account setup: a plain, email-verified, self-registered user CANNOT list
workspaces — `GET /workspace` returns `401 {"detail":"insufficient permission"}`.
Workspaces are an org/admin feature; the permission model is served from
`core-api.tuwaiq.edu.sa` (out of scope for this program).

Implication for the BOLA test: two self-registered accounts (labels `attacker`,
`victim`, identities 1 & 2) each own ZERO workspace objects, so the classic
"attacker reaches victim's workspace_id" test can't be set up from self-service
accounts. To test workspace IDOR you'd need operator-provided org/privileged
accounts. A normal-user BOLA test should instead target object-ID endpoints a
regular user CAN reach: `/activity/{id}`, `/team/{id}`, `/challenge/{id}`,
private-activity/challenge resources, etc.

Auth mechanics for reusing these accounts: [[tuwaiq-keycloak-auth-flow]].
