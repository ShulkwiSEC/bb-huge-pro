---
name: program-workspace-init
description: Correct on-disk layout and tooling for initializing a new bb-huge program workspace
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 39d2b599-a844-4c5f-975f-c891d78bc8f8
  modified: 2026-08-28T16:38:33.240Z
---

`bb_create_program` already auto-creates the workspace directory directly at
`programs/<workspace_slug>/` — **never** under a nested `workspaces/`
subfolder. `app/workspaces.py::ensure_program_workspace` writes the managed
files (`CLAUDE.md`, `.bb-hunt-progress`, `.bb-hunt-progress.jsonl`, and
symlinks to `.claude/`, `.mcp.json`, `memory/`, `graphify-out/`) the moment
the program is created via the portal API. Never hand-write or move those.

For the hand-written layer (`CLAUDE.local.md`, `README.md`, `Scope.txt`,
`Out-of-Scope.txt`, `Policy.txt`, `Rewards.txt`, `scope.yaml`, `notes.md`,
`recon/`, `findings/`, `reports/`), run
`.claude/skills/bb-huge/scripts/bb-init-workspace.py <program_id>` instead of
freehanding the files. It fetches the program record from the portal API and
writes that exact set, idempotently (skips existing files unless `--force`).
Pass `--scope-file/--out-of-scope-file/--policy-file/--rewards-file` pointing
at temp files when you already pulled richer text from the platform (h1-brain,
Intigriti, bugbounty.sa) — the default templates only derive from the thin
`scope_in`/`scope_out`/`notes` fields.

**Why:** During CoderHub init I freehanded a `programs/workspaces/coderhub/`
directory with an `AGENTS.md` file, duplicating and diverging from what the
portal already auto-created at `programs/coderhub/`. The `SKILL.md` Step 5
instructions themselves were the source of the mistake — they described the
wrong path (`./workspaces/<program-slug>/`) and wrong filename (`AGENTS.md`
instead of `CLAUDE.local.md`, which is what the portal-managed `CLAUDE.md`
itself tells you to use). Fixed by correcting `SKILL.md` Step 5/7 and adding
the script so the layout can't drift per-session again. See `programs/nournet/`
as the reference layout — it's what `programs/coderhub/` was made to match.

**How to apply:** Any time a new program is initialized (bugbounty.sa,
HackerOne, Intigriti, private, etc.), after `bb_create_program` returns,
run the script above rather than writing the workspace files by hand. If the
script or `SKILL.md` Step 5 ever describes a different path/filename again,
that's a regression — fix the doc/script, don't just work around it in the
one session.
