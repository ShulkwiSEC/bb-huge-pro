---
name: feedback-agent-file-interface
description: Prefer a plaintext workspace file the agent can cat/grep over an MCP/DB round-trip for state the agent reuses.
metadata:
  type: feedback
---

For state a hunting agent reuses across sessions (tokens, cookies, login creds),
the operator finds a **plaintext file in the program workspace** friendlier than an
MCP tool call — the agent just `cat`s/greps it, consistent with how coding agents
work and with the repo's existing file interfaces (CLAUDE.md, goal stacks,
`.bb-hunt-progress`).

**Why:** operator said giving the agent a workspace file to hold the token/etc is
"more friendly," citing agent/Claude-Code principles. Files are the native agent
interface; an MCP round-trip to fetch a session is friction.

**How to apply:** implemented 2026-09-11 as `programs/<slug>/secrets.md` — a plaintext
mirror of every identity + captured session, refreshed by the portal on each change
(`write_program_secrets` in `app/workspaces.py`, wired into API + web identity/session
routes; managed CLAUDE.md points the agent at it). DB stays the single source of
truth; the file is a READ mirror (writes go through `bb_save_session` /
`bb_update_identity`). Workspace dirs are git-ignored, so plaintext is safe (personal
single-operator portal, no vault by design — see [[feedback-self-register-accounts]]).
When adding future agent-consumed state, default to a workspace file mirror, not a
tool-only path. See [[identity-subsystem]].
