# Copilot program-workspace initialization

This file guides Copilot when creating or maintaining `programs/<workspace_slug>/`.
Read `AGENTS.md` and `CLAUDE.md` in this directory first; they are the shared
program-workspace contract and remain authoritative for initialization policy.

## Creating a workspace

1. Use the Portal program creation flow. It creates the managed workspace,
   initializes its separate Git repository, and links the provider harnesses.
2. Initialize the hand-written program layer with:

   ```bash
   python .claude/skills/bb-huge/scripts/bb-init-workspace.py <program_id>
   ```

   Run this command from the repository root.

3. For Copilot work, read `programs/<workspace_slug>/COPILOT.md` first. It
   directs the session to the authoritative `CONTEXT.md` or legacy `CLAUDE.md`
   and `scope.yaml`; those program-specific files, not this directory's shared
   guidance, define authorization and scope.

## Existing workspaces

Add the Copilot bootstrap and provider-awareness sections without migrating
program context architecture:

Run this from the repository root:

```bash
python .claude/skills/bb-huge/scripts/bb-init-workspace.py --all-workspaces
```

The operation is additive and idempotent: it creates or refreshes only its
managed `COPILOT.md` block and marked Copilot guidance in `AGENTS.md` and legacy
`CLAUDE.md`, preserving surrounding local content. Use the explicit
`--migrate-context` workflow only when a workspace is intentionally upgraded
to context v2.
