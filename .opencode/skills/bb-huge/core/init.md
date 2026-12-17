---
name: bb-huge/init
description: >
  Load this sub-skill when the user asks to initialize a new bug bounty program
  workspace via `/bb-huge init`, `init hunt workspace`, `start hunting`, or
  `new program`. Contains the full 7-step initialization sequence with
  platform-aware autofill for HackerOne, Intigriti, and unknown platforms.
---

# /bb-huge init — Hunt Workspace Initialization

## Trigger Phrases

- `/bb-huge init`
- `/bb-huge lets init hunt workspace for bug bounty on <program>`
- `init hunt workspace for <program>`
- `start hunting on <program>`
- `new program: <program>`

## CRITICAL — No Q&A Proliferation

Do NOT ask the user SOP-5 questions if you already have the
information from h1-brain, Intigriti API, or other program data sources. Autofill everything you
can, and only escalate for credentials/tokens that require human input. The INIT SEQUENCE is
designed to complete in <5 minutes with zero back-and-forth on program metadata.

---

## Platform-Aware Init Dispatch

Before starting the 7-step sequence, determine the **platform** and route accordingly:

| Platform | Data Source | Autofill Capability |
|----------|-------------|---------------------|
| **HackerOne** | h1-brain (`hack()`, `search_programs()`, `fetch_program_scopes()`) | Full — scope, tech stack, auth info, attack briefing, disclosed reports |
| **Intigriti** | Intigriti API (`get_program_details()`, `get_program_domains()`) | Partial — scope from API, credentials need user |
| **Inspectiv** | Inspectiv API (`GET /api/programs/{uuid}/` → `details` markdown) | Full — scope, tiers, RoE, exclusions, logo; credentials need user |
| **Bugcrowd / Other** | Web search, disclosed reports | Minimal — ask user for most fields |

**Rule:** If h1-brain has data → autofill. No exceptions. Never ask "what tech stack?"
when h1-brain already returned it.

---

## INIT SEQUENCE — 7 Steps (all required)

### Step 1 — Program Registry Check
```
bb_list_programs()
```
Check if this program already exists. If found → load it (skip Step 2), jump to Step 3.
If not found → proceed to Step 2.

### Step 2 — Create Program in Portal
```
bb_create_program({
  name: "<Program Name>",
  platform: "<hackerone|bugcrowd|intigriti|private|...>",
  program_url: "<link to program page if known>",
  logo_url: "/static/logos/<slug>.<ext>",
  scope_in: [],
  scope_out: []
})
```

**`logo_url` is required — set the REAL brand logo, not a favicon placeholder.**
Do NOT store the platform's signed `avatar` URL: it expires (~30 min) and 403s
once the signature is stripped. Instead download the image bytes and self-host:
1. Fetch the fresh avatar (`bbsa programs show <platform_id> --json` → `.avatar`),
   download it. If it is NOT the platform's generic default (several programs
   under one company share an identical placeholder — compare md5), save to
   `app/static/logos/<slug>.<ext>` and set `logo_url=/static/logos/<slug>.<ext>`
   (portal serves it same-origin, never expires).
2. If it IS the generic default, scrape the brand site instead (`og:image`,
   `apple-touch-icon`, `/assets/img/logo*.png`) and self-host the same way.
3. Only if no real logo is reachable, fall back to
   `https://www.google.com/s2/favicons?domain=<primary-domain>&sz=128`.

### Step 3 — Pull Program Brief
```
bb_get_program_brief(program_id)
```
This returns: scope, recent findings, open observations/hypotheses, recon summary.
Read every field. This is your ground truth.

### Step 4 — Load Context or Autofill (NO Q&A on known platforms)

**One question is always allowed here** — it doesn't count as the Q&A
proliferation this step otherwise forbids: ask once, before running the
Autofill Protocol, "Import your recent reports/recon/hypotheses for this
program, or start fresh?" Fresh skips the disclosed-reports/history import
in the protocols below; scope and tech stack still autofill either way.

```
bb_get_context(program_id)
```

- **If context exists** → load it, skip Q&A
- **If empty** → run **Autofill Protocol** (NOT user Q&A) based on platform:

#### HackerOne Autofill Protocol (automatic, zero user questions)

```
1. h1-brain_search_programs(query="<program name>")
   → extract program handle (slug) and program_id

2. h1-brain_hack(handle="<slug>")
   → attack briefing with:
     - In-scope domains/assets
     - Out-of-scope boundaries
     - Tech stack / descriptions
     - Auth mechanisms
     - Known vulnerabilities
     - Bounty range

3. (optional) h1-brain_search_disclosed_reports(program="<slug>", limit=5)
   → understanding of what kind of bugs pay on this program

4. Auto-save context from h1-brain data:
   bb_save_context({
     program_id: <id>,
     data: {
       "target_domains": ["<from h1-brain scope>"],
       "business_context": "<from program description>",
       "program_type": "private HackerOne",
       "tech_stack": ["<from h1-brain briefing>"],
       "auth_mechanism": "<from h1-brain>",
       "focus_areas": ["<derived from disclosed reports>"],
       "notes": "Autofilled from h1-brain. Credentials needed from user."
     }
   })
```

**Only escalate to user if**:
- No test account credentials in h1-brain → ask once: "What credentials do I use?"
- Auth tokens / API keys not in h1-brain → ask once
- Everything else → autofilled from h1-brain

#### Intigriti Autofill Protocol

**Full step-by-step playbook: `references/intigriti-program-init.md`** (locate the
GUID, pull scope+rules, create/assets/context/logo/workspace, report-import check).
Read it before running an Intigriti init. Summary:

```
1. get_programs(limit=500) → output overflows + auto-saves to a file;
   grep the saved file for '"handle": "<handle>"' to get the program GUID.

2. get_program_details(program_id="<guid>")
   → returns domains.content[] (type Wildcard/URL/iOS/Android + tier) AND
     rulesOfEngagement.content (description, automatedTooling, safeHarbour)
     INLINE — no separate get_program_domains/version_id call needed.

3. Classify scope: Wildcard/URL → web assets; iOS/Android → mobile_app assets.
   field = web if any web scope, else mobile (note mobile apps if mixed).

4. Capture behaviour-changing RoE rules into notes + bb_save_context:
   safe harbour, automated-scanner rule (a restriction or "no scanners" wording
   is a HARD manual-only constraint), disclosure policy, SLAs/bounty (VDP = 0).
   Also save the Intigriti Bug Bounty Tester Account Mail as
   `tester_account_email`; for this operator it is `shulkwisec@intigriti.me`.
```

**Only escalate to user for**: credentials, API keys, focus areas.

#### Inspectiv Autofill Protocol

**Full step-by-step playbook: `references/inspectiv-program-init.md`** (find the
UUID, pull `details`, create/assets/context/self-hosted-logo/workspace, clean
scope.yaml, report-import check). Read it before running an Inspectiv init. Summary:

```
1. API 403s a default UA — use `requests` with User-Agent "Mozilla/5.0" and
   Authorization: Token <INSPECTIV_API_TOKEN from .env>.
2. GET /api/programs/short-list/?search=<name> → uuid; name = title minus
   "(Updated M.DD)" (company_name is the parent org, NOT the program name).
3. GET /api/programs/{uuid}/ → the `details` markdown is the real scope/RoE;
   `domains[]` is only registrable domains, NOT the asset list. Parse `details`.
4. Capture PER-PROGRAM behaviour: X-Inspectiv-Tester header (always required),
   VPN (varies — BigCommerce yes, ftrack no), self-signup (usually none; creds via
   programs@inspectiv.com), tiers, and program-specific exclusions AND inverted
   inclusions (classes normally OOS that are IN scope for this program).
5. Self-host the `image` logo now — the signed S3 URL expires (~30 min).
6. Create → logo → assets → context → workspace, then OVERWRITE the
   script-generated scope.yaml with clean host entries. Inspectiv has no portal
   sync/submit UI — onboard it exactly like any other platform, via these MCP
   calls only.
7. GET /api/submissions/list/?program=<uuid> → count>0 means ask before importing.
```
```

#### Unknown Platform Fallback (last resort — minimize this path)

If no API/program data source is available, ask **exactly 3 questions** (no more):
1. Target domain(s) and what the app does
2. Test credentials
3. Any special auth headers

Then autofill everything else as "unknown" and save context.

### Step 5 — Scaffold Workspace Directory

**The portal already created the workspace directory in Step 2.** The moment
`bb_create_program` (`POST /api/v1/programs`) runs, `ensure_program_workspace`
(`app/workspaces.py`) creates it **directly at `programs/<workspace_slug>/`
— never nested under a `workspaces/` subfolder** — and writes the *managed*
files. New v2 workspaces receive canonical `CONTEXT.md`, thin
`opencode.md`/`AGENTS.md` bootstraps, `.agent-context-manifest.json`, the shared
`agent-modules` symlink, `.git/`, `.gitignore`, `PROGRESS.md`, and
symlinks to `bb-context`, every provider harness, `.mcp.json`, `memory/`, and
`graphify-out/`. Never hand-write or `cp` these managed files. Existing legacy
workspaces remain legacy until explicitly migrated.

**Hand-written files** (create only if missing — never overwrite existing):
```bash
python <skill-base-path>/scripts/bb-init-workspace.py <program_id>
```

This script creates: `opencode.local.md`, `README.md`, `Scope.txt`, `Out-of-Scope.txt`,
`Policy.txt`, `Rewards.txt`, `scope.yaml`, `notes.md`, `recon/`, `findings/`, `reports/`.
It is idempotent — safe to re-run; skips files that already exist unless `--force`.

In v2, `CONTEXT.md` carries the always-on program contract and hunting kernel.
`opencode.md` and `AGENTS.md` only bootstrap that canonical file; shared support
modules under `agent-modules/` are lazy-loaded on trigger. Lifecycle assessment
still routes through `vulnerability-evaluator`, and `report-writer` only runs for
a current non-stale `TRIAGED` evaluation. Executive prose consumes
`bb_get_executive_report`; agents never recalculate authoritative metrics.

To migrate a pre-v2 workspace, run the initializer once with
`<program_id> --migrate-context`. To verify without mutation, run
`bb-init-workspace.py --workspace programs/<slug> --check`.

### Step 6 — Attach Recon Sources

```bash
bb_batch_add_recon({ program_id, entries: [...] })
```

If h1-brain or disclosed reports provided subdomains/endpoints, import them now.
Never re-import duplicates (the tool deduplicates automatically).

### Step 7 — Verify and Report

1. `bb_get_program_brief(program_id)` — confirm everything is wired up
2. From the program workspace, run `bb script score _template --json` — confirm the shared script library and Graphify feedback path resolve without a portal round trip.
3. Report a one-paragraph summary:
   - Program name + platform
   - Scope (domains/endpoints count)
   - Tech stack (if known)
   - Context saved (yes/no)
   - Ready to hunt (yes/no)
4. Give the operator a ≤100-word prompt they can reuse for their *next*
   program, filled in with what you just created:
   ```
   Hello bb-huge, please install the following program <NAME> from <PLATFORM>.
   Please load and register all my recent reports/recon/hypothesis/observations
   into bb-huge. Ping me once you're done with the next steps from inside the
   program workspace: programs/<slug>/
   ```

---

## Completion Gate

Init is complete when ALL of the following are true:
- [ ] Program exists in portal with correct logo
- [ ] Brief pulled and read
- [ ] Context saved (autofilled or from user)
- [ ] Workspace scaffolded (hand-written files exist)
- [ ] Shared script library resolves from the workspace
- [ ] Recon imported (if available)
- [ ] Verification summary delivered

## Hunting Kickoff

Once init is complete and `tech_stack` is known (from `bb_get_context` or the
autofill protocol), don't hand the operator a generic "start hunting" prompt —
build one `/goal` prompt that names the most promising known asset and the
stack-specific vulnerability classes worth chasing first. Example, stack =
WordPress:

```
/goal Let's start hunting. Start by focusing on asset <xxx>. Use the JS
subagents to enumerate the surface and use WordPress subagents, WordPress
knowledge, and tools to gain at least medium, critical, and high
vulnerabilities, e.g. SQL Injection (SQLi), exposed metadata, outdated
plugins and themes that could lead to RCE / file upload / PHP2SHELL, etc.
```

Swap in the real stack's common vulnerability classes when it isn't
WordPress (e.g. a Java/Spring stack → deserialization/SSRF/actuator
exposure; a GraphQL API → introspection/batching/authz). If `tech_stack` is
unknown, fall back to the generic hunt prompt instead of guessing a stack.
