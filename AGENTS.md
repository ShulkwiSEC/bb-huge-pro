# bb-huge agent instructions

Read `CLAUDE.md` in full; despite its filename, it is the shared repository
contract for Claude, Codex, and OpenCode. Before substantial work, read the
active provider rules that govern the task; do not bulk-read unrelated rules or
re-read instructions already present in the provider prompt. Harness changes
must read every rule they modify or depend on.

`.claude/` is the only hand-authored harness source. Never edit generated
`.codex/{rules,agents,skills}` or `.opencode/{rules,agents}` directly;
change `.claude/` and run both `scripts/sync_*_harness.py` generators.

The interactive provider session owns reasoning. `mcp_server.py` is only the
stdio-to-REST bridge, `app/routes/api.py` owns API behavior, portal records are
durable operational truth, and `PROGRESS.md` is the compact execution state.
Use `bb-context assemble` to build bounded task packets from it and explicitly
retrieved Portal and Memory excerpts. Keep conversation transcripts out of durable
state. Each program workspace is an independent Git repository for durable artifacts.
Preserve unrelated work and never Git-commit, push, submit a
report, or contact a target without explicit operator authorization.

For simultaneous work, rely on Portal claims and focused task handoffs. Workers return results to
the lead, who verifies and integrates them into Portal, Memory when reusable, and `PROGRESS.md`.
Keep file outputs disjoint; do not create worker-specific continuity infrastructure.

All three providers follow the shared ReAct/OODA execution cycle, continuous
mission terminal states, Current Work State contract, context assembly, and claimed-task parallel
coordination in the active provider's generated `rules/orchestration.md`,
`rules/memory.md`, and `rules/team-mode.md`. Claim before dispatch, renew with
the same owner, and update `PROGRESS.md` before yielding.

Identify provider-authored portal mutations as `claude`, `codex`, or
`opencode`; never borrow another provider's identity. Scope, policy, secret
handling, and approval gates apply equally to every provider.

For Codex specialist delegation, select the native role named in
`.codex/agents/<role>.toml`. If native spawning is unavailable or fails, read
the complete canonical contract at `.claude/agents/<role>.md` and include it in
the delegated task; a task name alone is not a role contract.
