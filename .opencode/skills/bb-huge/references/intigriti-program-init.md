# Intigriti — program initialization playbook

Reusable recipe for onboarding one Intigriti program into the portal + workspace.
This is the platform-specific expansion of SKILL.md SOP-1 "Intigriti Autofill
Protocol". For SUBMITTING a report on Intigriti, use `intigriti-report-writing.md`
and `.opencode/rules/intigriti.md` instead — this file is only about init.

The operator gives you a `company/handle` (e.g. `randstad/bmc`,
`attentia/attentiavdp`). Everything below is derivable from the Intigriti MCP —
no operator Q&A unless a login/credential is actually needed.

## 0. Preconditions
- Intigriti MCP tools (`mcp__intigriti__*`) are connected.
- Portal is running (default `http://127.0.0.1:5500` — **not** :5000; see the
  workspace step). `DEV_KEY` and `BB_HUGE_URL` live in `.env`.

## 0.1 Tester account email
Every Intigriti program exposes a **Bug Bounty Tester Account Mail** in the
form `<intigriti_username>@intigriti.me`. For this operator, use
`shulkwisec@intigriti.me` as the target-account login identifier. If an identity
record is useful during init, save it with `bb_add_identity` and
`email_provider="manual"` (the address is not a disposable inbox). Do not infer
that the address provides mailbox access or credentials; those remain separate.

## 1. Find the program GUID + company handle
`get_programs(limit=500)` returns the full catalogue, which **overflows the tool
output limit and is auto-saved to a file** (the error message prints the path).
Do not try to read it whole — grep the saved file for the handle:

```bash
grep -n '"handle": "<handle>"' <saved-get_programs-file>   # e.g. "bmc"
```

Read the `"id"` a few lines above the match (the program GUID) and the
`webLinks.detail` URL a few lines below (confirms the `company/handle`). Watch
for handle collisions across companies — confirm the detail URL matches the
company the operator named.

## 2. Pull scope + rules in ONE call
```
get_program_details(program_id="<guid>")
```
This already returns, inline:
- `domains.content[]` — each `{ type, endpoint, tier, requiredSkills }`.
  `type.value` is one of `Wildcard`, `URL`, `iOS`, `Android`, `Other`, ...
- `rulesOfEngagement.content` — `description` (markdown policy),
  `testingRequirements.automatedTooling`, `safeHarbour`.

You do **not** need `get_program_domains`/`get_program_rules_of_engagement` with a
`version_id` for a normal init — those only fetch a *specific historical version*.
The details call gives the current one.

## 3. Classify scope
- `Wildcard` / `URL` / `Other` endpoints → web assets
  (`kind: domain` for `*.x` / roots, `subdomain`, or `api_host`).
- `iOS` / `Android` endpoints → `kind: mobile_app` (endpoint string is the app
  name, e.g. "My Attentia — Android"; `requiredSkills` usually includes
  `mobile_hacking`).
- Keep each asset's `tier` in its notes.
- **Program `field`:** `web` if any web scope exists, else `mobile`. If the
  program is mixed (web wildcard + mobile apps), set portal `field` to the
  primary web surface and record the mobile apps in scope + notes.

## 4. Read the RoE for behaviour-changing rules — capture, don't skim
From `rulesOfEngagement.content` extract and persist (into program `notes` AND
`bb_save_context`, so no agent re-asks and no rule gets lost):
- `safeHarbour` (bool).
- **Automated-tooling rule.** `automatedTooling: null` or `0` ≈ allowed; a
  non-null restrictive value, or "no automatic scanners / scanner submissions not
  accepted" wording in `description`, is a **hard constraint — hunt manually**.
  (BMC/`randstad/bmc` rejects all scanner submissions; capture it as a rule.)
- Disclosure policy (usually: no disclosure/PoC videos without written consent).
- Validation SLAs and reward model. A **VDP** has `min/maxBounty = 0` and is
  non-monetary (recognition only) — say so; don't promise payment.

## 5. Create the program
```
bb_create_program(
  name="<Name>", platform="Intigriti", field="<web|mobile>",
  program_url="https://app.intigriti.com/programs/<company>/<handle>/detail",
  workspace_slug="<handle>",
  scope_in="<markdown bullets: endpoint — type (tier), web/mobile>",
  scope_out="- Anything not listed above\n- <scanner rejection if applicable>",
  notes="Intigriti program_id: <guid> | handle <company/handle> | <type/status> | RULES: <safe harbour, scanner rule, disclosure, SLAs, bounty>")
```
`bb_create_program` has **no `logo_url` param** — the logo is a follow-up
`bb_update_program` (step 8). Creating the program auto-scaffolds the *managed*
workspace at `programs/<handle>/`.

## 6. Register assets
`bb_batch_add_assets(program_id, assets=[...])` — one call, every web + mobile
asset from step 3, each with `environment` and tier in `notes`.

## 7. Save pre-hunt context
`bb_save_context(program_id, data={...})` — platform, handle, scope (web +
mobile), safe harbour, the scanner rule, disclosure rule, SLAs/bounty, and
`tester_account_email: "shulkwisec@intigriti.me"`. This is what stops future
sessions from re-asking.

## 8. Logo (self-host — Intigriti has no bbsa avatar)
Scrape the brand site for a real logo and self-host it (portal serves
same-origin, never expires):
```bash
html=$(curl -sL -A "Mozilla/5.0" --max-time 20 "https://www.<brand-domain>")
# pull og:image, then apple-touch-icon as fallback; download the winner to:
#   app/static/logos/<handle>.<ext>
```
If the brand site is unreachable or has no usable image, fall back to
`https://www.google.com/s2/favicons?domain=<brand-domain>&sz=128`. Then:
```
bb_update_program(id=<program_id>, logo_url="/static/logos/<handle>.<ext>")
```
Do this **before** the workspace step: `bb_update_program` (a program PATCH) can
clobber `.bb-hunt-progress`, so set the logo while the progress file is still the
fresh managed default.

## 9. Scaffold the hand-written workspace layer
`bb-init-workspace.py` defaults to `http://127.0.0.1:5500`. **Pass the portal URL and
key explicitly when your instance differs**, and feed the richer RoE text through the file flags
(don't accept the thin scope-derived default):
```bash
BB_HUGE_URL=http://127.0.0.1:5500 DEV_KEY=<key> \
python .opencode/skills/bb-huge/scripts/bb-init-workspace.py <program_id> \
  --scope-file /tmp/scope.txt --out-of-scope-file /tmp/oos.txt \
  --policy-file /tmp/policy.txt --rewards-file /tmp/rewards.txt
```
Build the four temp files from the RoE `description` + domain list.

## 10. Existing-report import — N/A for Intigriti
The Intigriti MCP here exposes no "my submissions" list, and a public program you
are not following has none. **Skip the bugbounty.sa-style import step.** If the
operator says they have filed reports on the program, mirror them by hand into
`programs/<handle>/reports/` and matching `bb_create_finding` records.

## 11. Verify
- `programs/<handle>/scope.yaml` has the in-scope entries.
- Workspace tree present (`findings/`, `recon/`, `reports/`, `scope.yaml`,
  `CLAUDE.local.md`, `Scope/Policy/Rewards.txt`). New v2 workspaces also have
  `CONTEXT.md`, thin `CLAUDE.md`/`AGENTS.md`, `.agent-context-manifest.json`, and
  the shared `agent-modules` symlink. Validate with
  `bb-init-workspace.py --workspace programs/<handle> --check`.
- `bb_get_program_brief(program_id)` shows scope + assets + context + logo.

## Scaling to another platform
To add an init playbook for a new platform, copy this file's shape: (1) locate
the program via that platform's MCP/list, (2) pull scope + rules in the fewest
calls, (3) create program → assets → context → self-hosted logo → workspace,
(4) do the platform-specific existing-report-import check. Keep one
`references/<platform>-program-init.md` per platform and link it from SKILL.md
SOP-1 and `.opencode/rules/<platform>.md`.
