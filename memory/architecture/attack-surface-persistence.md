---
type: architecture
status: current
tags: [recon, hunters, mcp, workspace]
---

# Attack surface persistence (recon-agent + hunters)

`recon-agent` and every vuln-class hunter agent (`.opencode/agents/*hunter*.md`) hold
`bb_add_asset`/`bb_add_endpoint`/`bb_add_recon`; `recon-agent` also holds the bulk
`bb_batch_add_assets`/`bb_batch_add_endpoints`/`bb_batch_add_recon` variants matched to
its `.txt`-file recon pipeline. Each agent body instructs persisting a newly found
in-scope asset/endpoint/param/tech fingerprint to the portal as it's found, not only to
local `recon/*.txt` files or handoff prose — before that fix, discovered surface only
lived in per-session local files and was lost across sessions/providers.

`app/workspaces.py::_managed_prompt()` (generated `opencode.md`) and
`bb-init-workspace.py::render_agents_md()` (generated `AGENTS.md`) both carry the same
`## Workflow` / `## bb-huge Portal` instruction, so a freshly onboarded program gets the
contract automatically; existing programs needed one-time regeneration (`opencode.md` via
portal restart re-running `ensure_program_workspace` for every `Program` row —
`app/__init__.py` calls it on every `create_app()`; `AGENTS.md` needed a direct
`render_agents_md()` write per program since the CLI's default merge only touches the
three managed blocks, not this section — `--force` would have clobbered hand-edited
Scope.txt/Policy.txt/README.md too).

`recon-agent`'s "never write portal or shared current-work state" boundary is scoped to
findings/lifecycle, not discovered-surface state — it may still never touch findings.

See [[program-workspaces]], [[reference_harness_integrity]] (agent-memory), and the MCP
surface tools listed in `documentations/system/04-components.md` §Surface.
