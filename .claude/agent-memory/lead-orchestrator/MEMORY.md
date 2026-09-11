# Lead orchestrator memory

- The portal and per-program continuity files are lifecycle truth; chat is not.
- Route through `.claude/coordinators.json` and `.claude/rules/orchestration.md`.
- Formatting-rule changes require re-dispatching affected stored reports.
- [Program workspace init](program_workspace_init.md) — workspace lives at `programs/<slug>/` (portal auto-creates it), never `programs/workspaces/<slug>/`; use `bb-init-workspace.py` for the hand-written files.
- [Recon agent scan intensity](feedback_recon_agent_scan_intensity.md) — cap nuclei to one pass, no rate-limit-escalating reruns; user had to manually stop an over-scanning recon-agent.
- [Persist auth sessions](feedback_persist_auth_sessions.md) — authenticated-hunting forks must call bb_save_session right after login or the next fork can't resume.
- [Flagyard/Tuwaiq shared auth](project_flagyard_tuwaiq_shared_auth.md) — Flagyard (prog 5) auth runs through Tuwaiq's Keycloak (sso.tuwaiq.edu.sa); curl registration there is unreliable as of 2026-08-30, check for an existing session first.
- [Self-register accounts](feedback_self_register_accounts.md) — dont stop to ask the operator for a target login; use bb_provision_identity/bb_read_inbox. Self-registration is always available (gate removed 2026-09-11).
- [Portal ops: URL & gate](portal_ops_url_and_gate.md) — portal is on :5500 not 5000; self-registration gate removed 2026-09-11; program PATCH clobbers .bb-hunt-progress (back it up).
- [Init-workspace env](tool_init_workspace_env.md) — bb-init-workspace.py defaults to :5000 and 404s; pass BB_HUGE_URL=:5500 + DEV_KEY in subprocess env.
- [Program logo url](feedback_program_logo_url.md) — program init must set a REAL self-hosted brand logo (app/static/logos/<slug>), not a favicon/expiring avatar; scrape site if platform avatar is the shared generic default.
- [oh-my-ctf prior art](reference_oh_my_ctf_prior_art.md) — /data/Work/oh-my-ctf is the built-out CTF version; reuse its tri-harness sync, dynamic prompt (providers/instructions.py), file-based goal stack, and cognitive-purpose memory. Full: documentations/sdk-references/.
- [Validate pasted token length](feedback_validate_pasted_token_length.md) — operator-pasted JWTs can arrive truncated (short signature) yet decode+look valid; check segment lengths (RS256 sig ≈342 chars) before debugging a 401. api.flagyard REST auth = Bearer keycloak access_token.
- [Scope guard markdown fail-closed](reference_scope_guard_markdown_failclosed.md) — runtime guard reads the program-record scope_in (not scope.yaml) and fail-closed-blocks ALL egress if it can't parse markdown-bulleted scope; fixed+verified 2026-09-11.
- [System-build agents](project_system_build_agents.md) — dev-lifecycle-architect, deployment-architect, ux-lead/web/cli build bb-huge itself (NOT in coordinators.json); docs in documentations/system/.
- [Commit on main](feedback_commit_on_main.md) — operator wants commits straight on main, no feature branches; still exclude other sessions' unrelated changes.
- [Web hunting agent buildout](project_web_hunting_agent_buildout.md) — plan to add 15 vuln-class web hunting agents + playbooks across all 3 harnesses; catalog at memory/research/bb-hunting-agent-roster.md, awaiting sign-off before authoring.
- [Agent file interface](feedback_agent_file_interface.md) — prefer a plaintext workspace file (e.g. programs/<slug>/secrets.md) the agent can cat over an MCP/DB fetch; DB stays source of truth, file is a read mirror.
