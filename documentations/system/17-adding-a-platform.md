---
title: "17 — Adding a bug bounty platform (end-to-end runbook)"
tags:
  - Reports
  - Operations
---

# 17 — Adding a bug bounty platform (end-to-end runbook)

The repeatable procedure for onboarding a new platform (e.g. HackerOne, Bugcrowd,
Intigriti, YesWeHack — and the next one you add). Covers the report-style reference,
the platform-aware workspace generator, the MCP/tooling wiring across all three
harnesses, migrating existing workspaces, validation, and the gotchas already hit.

`15-platform-reporting.md` explains the *reporting rules* conceptually; this file is
the *operational checklist*. Do the steps in order. Edit only canonical `.opencode/`
sources (and portal `app/`); `.opencode/` and `.opencode/` are generated.

---

## 0. Research first (don't guess)

For each platform collect, with sources: report-writing rules (official + community),
submission form fields, severity model (CVSS? taxonomy? triager-owned?), markdown vs
rich-text support, attachment limits, triage/rejection states, and any **MCP server or
API/CLI tooling** (official > community read-only > none). Also search for prior-art
skills/agents to adapt (github, skills.sh, `npx skills find <platform>`).

Efficient pattern: dispatch one `general-purpose` research subagent per platform in
parallel, each returning one structured markdown report. Give it the existing
`report-style-bugbountysa.txt` as the template to match. Verify claims marked
UNVERIFIED against the live platform before relying on them.

---

## 1. Register the platform in the portal enum

`app/models.py` → `PLATFORMS` list. The value you add is what appears in the program
dropdown and drives every `platform`-keyed lookup below. Use the display name
(e.g. `"YesWeHack"`); code normalizes with `.lower().replace(" ","").replace("-","")`.

---

## 2. Write the report-style reference

`.opencode/references/report-style-<platform>.md` (or `.txt` for a non-Markdown platform
like Bugbounty.sa). Include: title format, submission-form field map, body template,
severity ownership, markdown/attachment limits, rejection states, a **Tooling** section
(API base+auth, MCP, token env var), and an **operator gate** note. Point at the quality
bar: `.opencode/references/report-example-bugbountysa.md` (the platform-agnostic gold
standard — reuse its structure, not its values).

Also save durable operational facts to `memory/platforms/<platform>.md`.

If the platform already has a fuller skill reference (e.g. Intigriti's
`.opencode/skills/bb-huge/references/intigriti-report-writing.md`), extend that instead of
duplicating, and just add the Tooling section.

---

## 3. Route it in the reporting rule

`.opencode/rules/reporting.md` → add the platform to the "platform reference selected by
the program documents" bullet list so the report-writer loads the right file.

---

## 4. Make the workspace generator platform-aware (CRITICAL — easy to miss)

The generated `opencode.md`/`AGENTS.md`/`opencode.local.md` must point at the correct report
reference and the correct submission mechanics — NOT hardcode one platform (this was a
real bug: every workspace said "use the bbsa CLI"). There is a `platform_report_guidance(platform)`
helper in **two** places — update both:

- `app/workspaces.py` — used by the portal-generated `opencode.md`.
- `.opencode/skills/bb-huge/scripts/bb-init-workspace.py` — used by `AGENTS.md` +
  `opencode.local.md`.

Add your platform's `(report_reference, submission_sync)` case to both maps. Keep the
irreversible-push / bbsa-specific language behind the bugbounty.sa branch; other
platforms use the generic operator-gated line.

Verify: render every platform through both generators and assert no wrong-platform
tooling leaks and no unrendered `{...}` placeholders (see step 8).

---

## 5. Wire the MCP / tooling across all three harnesses

Only wire a server you have **verified starts**. Prefer official + read-only. bb-huge
never auto-submits externally — read-only intel only; any write tool stays behind the
operator gate.

1. **Vendor it reproducibly.** Add the repo to `scripts/setup_platform_mcps.sh` (clones
   into `mcp_servers/<name>-mcp/`, pre-warms deps) and gitignore the clone
   (`mcp_servers/<name>-mcp/` in `.gitignore`). Don't vendor third-party code into git
   history.
2. **Add a launch recipe** to `scripts/run_platform_mcp.py` `SERVERS` — the wrapper loads
   the repo `.env` (so tokens never sit in a tracked file) and execs the verified command.
3. **Register it, enabled, in all three:**
   - `.mcp.json` (opencode — **gitignored**, holds tokens; use `${VAR}` interpolation).
   - `.opencode/opencode.json` (`"type":"local"`, `"enabled":true`).
   - the opencode generator block in `scripts/sync_opencode_harness.py` (TOML has no clean
     disable flag — an active `[mcp_servers.<name>]` block, or `#`-commented to ship off).
4. **Add any token slot** to `.env.example` (and document it). Provider MCP commands
   launch through `/usr/bin/zsh -fc`, source `~/.zshrc` with `set -a`, suppress profile
   output, then `exec` the server. This supports non-exported assignments without
   contaminating MCP stdio; each Python wrapper retains `.env` as fallback.

If no runnable/safe MCP exists, document the API/CLI in the reference and stop — don't
ship a guessed or broken server.

---

## 6. Regenerate the provider harnesses

```bash
python3 scripts/sync_opencode_harness.py
python3 scripts/sync_opencode_harness.py
```

Never hand-edit `.opencode/` or `.opencode/`.

---

## 7. Migrate existing program workspaces (apply the update, don't just fix the template)

Templates only affect *future* files. Refresh the two **managed** files for existing
programs — `opencode.md` (portal-managed, rewritten every `ensure_program_workspace`) and
`AGENTS.md` (harness context). **Never** blanket `--force` the initializer: it would
clobber hand-edited `scope.yaml` / `Policy.txt` / `notes.md` / `opencode.local.md`.

```python
# .venv/bin/python - <<'EOF'
from app import create_app, db
from app.models import Program
from app import workspaces as W
import importlib.util
spec = importlib.util.spec_from_file_location("bbinit", ".opencode/skills/bb-huge/scripts/bb-init-workspace.py")
bbinit = importlib.util.module_from_spec(spec); spec.loader.exec_module(bbinit)
app = create_app()
with app.app_context():
    for p in Program.query.order_by(Program.id):
        ws = W.ensure_program_workspace(p)          # rewrites opencode.md
        pd = {"id":p.id,"name":p.name,"workspace_slug":p.workspace_slug,"platform":p.platform,
              "program_url":p.program_url,"scope_in":p.scope_in,"scope_out":p.scope_out,"notes":p.notes}
        (ws/"AGENTS.md").write_text(bbinit.render_agents_md(pd), encoding="utf-8")
EOF
```

Program workspaces live under `programs/<slug>/` and are gitignored (private) — nothing
to commit; changes take effect next session.

---

## 8. Validate

```bash
.venv/bin/python -m pytest -q tests/test_harness_parity.py tests/test_harness_doctor.py \
  tests/test_workspaces.py tests/test_report_export.py
python3 -c "import json,tomllib; json.load(open('.mcp.json')); \
  json.load(open('.opencode/opencode.json')); tomllib.load(open('.opencode/config.toml','rb'))"
python scripts/run_platform_mcp.py <name> </dev/null   # server starts (Ctrl-C / times out = ok)
./memory/rebuild.sh                                     # then a graphify query to confirm retrieval
```

Also render both workspace generators across all platforms and assert no wrong-platform
tooling leak and no `{...}` placeholders.

---

## 9. Commit conventions

- Edit canonical `.opencode/` + portal `app/`; commit the regenerated `.opencode/config.toml`
  and `.opencode/*` too (they're tracked). `.opencode/skills/` and `.mcp.json` are
  gitignored — don't force-add them.
- Commit straight on `main` (operator preference); exclude unrelated other-session
  changes (e.g. stray `documentations/` edits).
- Never commit secrets. `graphify-out/` is gitignored.

---

## Gotchas already learned (save yourself the debugging)

- **mcp SDK 2.x breaks v1 servers.** Community servers importing `mcp.server.fastmcp`
  (FastMCP) or `mcp.server.Server` low-level APIs fail against mcp 2.x. Fix: pin `mcp<2`
  (see the Bugcrowd/Intigriti recipes in `run_platform_mcp.py`), or use the server's
  `uv.lock` with `uv run --locked` (YesWeHack).
- **Neither community server shipped a console-script entry** — run `server.py` directly
  via `uv run`; there is no clean `uvx --from git+...` one-liner.
- **`.mcp.json` is gitignored** (secrets), so opencode's enable flags are per-machine. The
  shareable record is the OpenCode config + opencode generator + references + `.env.example`.
- **HackerOne's former Docker image can disappear** — use the vendored public,
  read-only stdlib server through `run_platform_mcp.py` so every provider gets the
  same launch behavior without a daemon or token.
- **Some servers exit without a token** (Intigriti raises on construct); others error
  only on tool use (Bugcrowd). Enabling by default = startup/connection noise until the
  token exists. Disable any unused server.
- **Two `platform_report_guidance` copies** (portal + initializer) must stay in sync.
- **Verify a server starts before wiring it.** Don't ship guessed run-commands.

---

## Definition of done

A fresh provider session, given a program on the new platform, can: load the correct
report-style reference; produce a copy-ready body in the right syntax with only supported
fields; state who owns severity; get a platform-correct `opencode.md`/`AGENTS.md`; use the
platform MCP (if wired) for read-only intel; and stop before external submission unless
the operator authorizes it.
