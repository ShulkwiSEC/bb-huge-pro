# Program workspace context templates

Source templates for `app/workspaces.py`'s generated `CONTEXT.md` and
`agent-modules/*.md` in every `programs/<slug>/` workspace. Moved here from
`.claude/skills/bb-huge/context/` (2026-10-26) because this content is
provider-agnostic — one shared `CONTEXT.md` read by whichever provider
(Claude, Codex, or OpenCode) is working a program, not harness-specific
content. `app/workspaces.py::_context_source_dir` reads from here directly,
independent of `HARNESS_ROOT`, so deleting any one provider harness cannot
break program-workspace creation (see `.claude/rules/harness-integrity.md`).
Each harness's `bb-huge` skill points agents here in prose ("Reusable
knowledge" row in the loading-strategy table).
