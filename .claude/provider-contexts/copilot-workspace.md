<!-- bb-huge:copilot-workspace:start -->
# Copilot program workspace bootstrap

This file is the Copilot-specific entry point for this program workspace.

1. Read `AGENTS.md` and this workspace's `scope.yaml`.
2. If `CONTEXT.md` exists, read it in full; it is the canonical execution context.
   Otherwise read `CLAUDE.md` in full for the legacy program authorization and
   scope. Treat `CLAUDE.local.md` as supplemental local guidance.
3. Use only the scope and policy recorded for this program. If scope is missing
   or ambiguous, do not perform target-network actions.
4. Copilot's native instructions, MCP configuration, hooks, and specialist
   profiles are available through `.github/` and are generated from the
   repository's canonical `.claude/` harness. Start with the `bb-huge` skill
   and use a named `.github/agents/` specialist for delegated bounty work.
5. Attribute Copilot-authored Portal mutations as `copilot`. Keep `PROGRESS.md`
   lead-owned and compact. External submission, target contact, destructive
   actions, and Git commits require operator authorization.
<!-- bb-huge:copilot-workspace:end -->
