# Playbook — adding a bug bounty platform to bb-huge

Reusable workflow for onboarding a new platform (report style + MCP/tooling + workspace
generator + migration) the way it was done for HackerOne/Bugcrowd/Intigriti/YesWeHack.

Full runbook: [[documentations/system/17-adding-a-platform|17-adding-a-platform.md]].
Reporting-rules concept: [[documentations/system/15-platform-reporting|15-platform-reporting.md]].

## Order of operations
1. Research (parallel `general-purpose` subagents): official + community report rules,
   form fields, severity model, markdown/attachments, triage states, MCP/API/CLI tooling,
   prior-art skills. Match `report-style-bugbountysa.txt` as the template.
2. `app/models.py` `PLATFORMS` — register the platform value.
3. `.opencode/references/report-style-<platform>.md` — format + fields + Tooling + operator
   gate; point at the gold standard `report-example-bugbountysa.md`. Durable facts →
   `memory/platforms/<platform>.md`.
4. `.opencode/rules/reporting.md` — add the platform route.
5. `platform_report_guidance()` in BOTH `app/workspaces.py` and
   `.opencode/skills/bb-huge/scripts/bb-init-workspace.py` (opencode.md/AGENTS.md/opencode.local.md
   must not hardcode one platform's submission tooling).
6. MCP: verify a server starts, then add to `scripts/run_platform_mcp.py` +
   `scripts/setup_platform_mcps.sh` + gitignore the clone + `.env.example` token +
   enable in `.mcp.json` / `.opencode/opencode.json` / opencode generator.
7. `scripts/sync_opencode_harness.py` + `scripts/sync_opencode_harness.py`.
8. Migrate existing workspaces: rewrite opencode.md (`ensure_program_workspace`) + AGENTS.md
   only — never `--force` (clobbers hand-edited scope/policy).
9. Tests (parity, doctor, workspaces, report_export) + `memory/rebuild.sh` + commit.

## Load-bearing gotchas
- Community MCPs break on mcp SDK 2.x → pin `mcp<2` or use their `uv.lock` (`uv run --locked`).
- `.mcp.json` and `.opencode/skills/` are gitignored; `.opencode/config.toml` + `.opencode/*` are tracked.
- HackerOne MCP is Docker (needs daemon; TOKEN = base64("user:api_key")).
- Two `platform_report_guidance` copies must stay in sync.
- bb-huge never auto-submits externally — platform tooling is read-only intel.

**Why:** platform onboarding is recurring and multi-surface; missing the workspace-generator
or MCP wiring leaves a platform half-integrated.
**How to apply:** open the runbook, work top to bottom, don't skip step 5 or 8.
