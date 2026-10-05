# Agent instructions — programs/

Read the repository-root `AGENTS.md` and `CLAUDE.md` first.

This directory holds one local workspace per bb-huge portal program, at
`programs/<workspace_slug>/`. **Never nest a `workspaces/` subfolder** —
that's a past mistake, not a convention. See `README.md` for what a workspace
contains.

## Initializing a new program

1. Look up or create the program in the portal (`bb_list_programs` then
   `bb_create_program`, per `.claude/skills/bb-huge/SKILL.md` SOP-1/init
   sequence). This alone creates `programs/<workspace_slug>/` with the
   *managed* files. New workspaces get canonical `CONTEXT.md`, thin
   `CLAUDE.md`/`AGENTS.md` bootstraps, a Copilot-specific `COPILOT.md` bootstrap,
   `.agent-context-manifest.json`, a shared
   `agent-modules` symlink, `PROGRESS.md`, bounded context support, and symlinks
   to `.claude/`, `.codex/`, `.opencode/`, `.github/`, `.mcp.json`, `memory/`, and
   `graphify-out/` (`app/workspaces.py::ensure_program_workspace`). Existing
   legacy workspaces are deliberately NOT auto-migrated by a harness upgrade;
   migrate them explicitly with `bb-init-workspace.py <program_id>
   --migrate-context`. Never hand-write managed context/bootstrap files.
   Always set `logo_url` on create (required), and prefer the REAL brand logo
   over a favicon placeholder. The bugbounty.sa `avatar` is a signed OSS link
   that expires (~30 min) and 403s once stripped — don't store the URL. Instead
   download the image bytes now and self-host it:
   - Fetch the fresh `avatar` (`bbsa programs show <platform_id> --json` →
     `.avatar`), download it, and if it isn't the platform's generic default
     (several programs under one company share an identical placeholder — check
     the md5), save it to `app/static/logos/<slug>.<ext>` and set
     `logo_url=/static/logos/<slug>.<ext>` (portal serves it same-origin).
   - If the avatar is the generic default, scrape the brand site instead
     (`og:image`, `apple-touch-icon`, `/assets/img/logo*.png`) and self-host
     the same way.
   - Only if no real logo is reachable, fall back to
     `https://www.google.com/s2/favicons?domain=<primary-domain>&sz=128`.
2. Save pre-hunt context (`bb_save_context`) and register in-scope assets
   (`bb_batch_add_assets`).
   The managed `PROGRESS.md` records only the current goal, completed work, important decisions,
   open questions, blockers, next action, and critical references. Work uses Observe → Orient →
   Decide → Act → Verify; use Portal claims for task ownership and renew long claims with the same owner.
   Every generated program context carries the same specialist pipeline:
   `vulnerability-evaluator` acts as the Triage Specialist and invokes the
   authoritative `vuln-eval-2` core; only a current, non-stale `TRIAGED`
   evaluation proceeds to `report-writer` for platform or executive prose.
   The Writer consumes `bb_get_executive_report` for metrics and never
   recalculates lifecycle, severity, counts, or remediation state. These two
   stages are sequential for one finding and external submission remains
   operator-gated.
3. Run the initializer script for the hand-written layer instead of
   freehanding files:
   From the repository root:
   ```bash
   python .claude/skills/bb-huge/scripts/bb-init-workspace.py <program_id>
   ```
   It writes the hand-written/local layer: `CLAUDE.local.md`, `README.md`,
   `COPILOT.md`, `Scope.txt`, `Out-of-Scope.txt`, `Policy.txt`, `Rewards.txt`, `scope.yaml`,
   `notes.md`, and `recon/`/`findings/`/`reports/` — idempotent, skips files that
   already exist unless `--force`. To add/repair the Copilot bootstrap across
   existing workspaces without changing their scope or context architecture, run
   the following from the repository root:
   `python .claude/skills/bb-huge/scripts/bb-init-workspace.py --all-workspaces`.
   For a legacy workspace, add
   `--migrate-context` once to create the canonical context/bootstrap layer.
   Validate any v2 workspace read-only with
   `bb-init-workspace.py --workspace <path> --check`. Pass `--scope-file`/`--out-of-scope-file`/
   `--policy-file`/`--rewards-file` (each pointing at a temp file) when you
   already pulled richer scope/policy/reward text from the platform
   (bugbounty.sa, h1-brain, Intigriti) — the defaults only derive from the
   thin `scope_in`/`scope_out`/`notes` fields on the portal record.
4. Check whether the platform already has reports submitted for this program
   (e.g. Bugbounty.sa via `bbsa reports list` / `mcp__bugbounty_sa__list_reports`,
   matched against the platform `program_id` recorded in the portal program's
   `notes` — see the active provider's `skills/bb-huge/SKILL.md` SOP-1 step 4).
   If any exist,
   ask the user whether to import them — do not import silently. If approved,
   for each report: create the matching finding in bb-huge (`bb_create_finding`,
   status mirroring the platform verdict) **and** write a copy into the new
   workspace's `reports/` directory so the local workspace has the same record.

`programs/nournet/` remains the reference for the hand-written/local layer; new v2 workspaces add the managed context/bootstrap files described above.

## Recon workspace navigation

Once a workspace has recon data, query `recon/{discovery,liveness,historical,
js_miner,misconfigs}/*.jsonl` with grep/rg/jq/head/tail — never bulk-read a `.jsonl`
file into context — and check `recommended_next_actions`
(`bb_get_program_brief`, mirrored to `recon/NEXT_ACTIONS.generated.md`) before
guessing a next step. Full navigation table, query one-liners, target
prioritization, and 403/429 handling: your active harness's
`skills/bb-huge/references/bb-recon.md` ("Agent Workspace Navigation").

## Working inside a workspace

Once a workspace exists, `cd programs/<slug>/` (or dispatch a specialist
there). In v2 workspaces, `CONTEXT.md` is the canonical execution context;
`CLAUDE.md`, `AGENTS.md`, and `COPILOT.md` are provider bootstraps, while
`CLAUDE.local.md` is the preserved local overlay. Load `agent-modules/*.md` only
when the trigger in `CONTEXT.md` fires. Legacy workspaces keep their previous
layout until migrated with the one-time current-state migration command. Do not duplicate program instructions here.
