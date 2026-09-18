---
name: init-workspace-merge-blocks
description: bb-init-workspace.py's marker-delimited merge-block pattern for pushing new AGENTS.md/CLAUDE.local.md content into existing program workspaces without overwriting hand-written text
metadata:
  type: reference
---

`.claude/skills/bb-huge/scripts/bb-init-workspace.py` renders `AGENTS.md` and
`CLAUDE.local.md` fresh for a brand-new workspace (`render_agents_md`/
`render_claude_local`, both f-strings), but for an **existing** workspace it never
overwrites the file — it splices one or more marker-delimited blocks in place via a
`merge_<name>_block(text)` function (`CONTINUITY_START/END`,
`SCRIPT_LIBRARY_START/END`, `SPECIALIST_PIPELINE_START/END`,
`RECON_NAV_START/END` as of 2026-09-19). Each merger: if both markers are already
present, replace only the text between them; otherwise append the block at the end.
Re-running is idempotent (verified in `tests/test_init_workspace.py` and the script's
own `--selftest`).

`main()`'s existing-file update loop only wires mergers for `AGENTS.md` and
`CLAUDE.local.md` (a `mergers = {filename: merger_fn}` dict) — every other file in
`FILES` (`README.md`, `Scope.txt`, `scope.yaml`, ...) is still skip-if-exists,
overwrite-only-with-`--force`. Adding a new cross-provider methodology delta means:
add `NEW_START/END` + `NEW_BLOCK` constants, splice `{NEW_BLOCK}` into both render
functions at the right spot, add `merge_new_block()`, and add it to both the render
call chain and the `mergers` dict — do not hand-edit any per-program file directly.

**`CLAUDE.local.md` intentionally carries fewer managed blocks than `AGENTS.md`.**
Claude already gets continuity/script-library/specialist-pipeline instructions via
`.claude/rules/*.md` auto-load + the portal-managed `CLAUDE.md` (see
`[[lesson_continuity_simplification]]` in the lead-orchestrator memory — every
`.claude/rules/*.md` auto-loads into every session). Codex/OpenCode read `AGENTS.md`
only and don't get that auto-load, so `AGENTS.md` embeds those blocks explicitly.
A genuinely new cross-provider methodology gap (e.g. recon workspace navigation) is
NOT already covered by `.claude/rules/*.md` for Claude either, so it still needs its
own block merged into both files — check whether the content is already covered by
an auto-loading rule before assuming `CLAUDE.local.md` needs a new block.

**Per-program workspaces (`programs/<slug>/`) are each their own separate git repo**
(`.git` dir created at workspace-init time, see `tests/test_workspaces.py`), and
`programs/*` is gitignored in the main bb-huge repo except `README.md`/`AGENTS.md`/
`CLAUDE.md` at the `programs/` root. A bulk edit across all program workspaces
(e.g. applying a new merge block to every existing program) never shows up in the
main repo's `git status`/`git diff` and is not covered by a main-repo commit — each
workspace's own git history needs an operator-authorized commit inside that
workspace, per `.claude/rules/memory.md`/`team-mode.md` ("Git commits of workspace
artifacts still require explicit operator authorization"). A bulk-update script can
apply the merge function directly (`importlib.util.spec_from_file_location` to import
the hyphenated `bb-init-workspace.py` as a module, matching
`tests/test_harness_parity.py`'s pattern for `sync_*_harness.py`) without needing the
portal API — the merge functions operate on file text only, not the program dict.

See also [[program_recon_pipeline_modular_split]] for the recon mirror-tree layout
these blocks now point agents at.
