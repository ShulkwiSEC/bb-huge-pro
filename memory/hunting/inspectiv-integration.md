---
type: platform
tags: [inspectiv, mcp, bbscope, reporting]
---

# Inspectiv integration

The Inspectiv researcher platform (`api.bounty.inspectiv.com`, DRF `Token` auth)
is wired into every surface from `mcp_servers/inspectiv-mcp/`:

- **MCP server** — 11 tools (read-only + `submit_report` dry-run-by-default);
  registered for bb-huge (`.mcp.json`), opencode (`.opencode/config.toml`), and
  OpenCode (`.opencode/opencode.json`) via `scripts/run_platform_mcp.py inspectiv`.
- **Portal** — "↻ Sync Inspectiv" on the Programs page upserts all 34 programs
  (keyed on listing title — company_name is the parent org, e.g. Razer ×7 listings)
  with real `scope_in` and workspaces; "Submit → Inspectiv" button on the finding
  page (modal prefills
  from the finding, preview-payload then confirmed submit; submission uuid
  tracked in `findings.inspectiv_submission_uuid`, status auto-flips to
  `reported`). Server-side client in `app/inspectiv.py`; token stays in `.env`.
- **bbscope** — `bbscope poll inspectiv -t <token> -o tu` (patched v2 build in
  `~/go/bin/bbscope`; PR-ready patch in the MCP folder).
- **Hermes Agent** — installed at `~/.hermes/` (v0.21.5, `~/.local/bin/hermes`);
  `hermes/setup-hermes.sh` wired the server (verified: `hermes mcp test
  inspectiv` → connected, 11 tools) + `inspectiv-bugbounty` skill.

Report submission goes through `POST /api/submissions/new/`
(`program_uuid` + `title` required; no severity field — the program triages).
Always dry-run first; a real submit files a report under the operator's
account. Program scope is `domains[]` from `GET /api/programs/{uuid}/`.

See [[platforms]] and [[reporting]].
