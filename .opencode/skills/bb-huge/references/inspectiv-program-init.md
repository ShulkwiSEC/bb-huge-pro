# Inspectiv — program initialization playbook

Reusable recipe for onboarding one Inspectiv program into the portal + workspace.
This is the platform-specific expansion of `core/init.md` autofill. For SUBMITTING
a report on Inspectiv use `.opencode/references/report-style-inspectiv.md`; for
platform operational facts (triage tiers, conduct, legal) see
`memory/platforms/inspectiv.md`. This file is only about init.

The operator gives you a program **UUID** (e.g. `XBBH3DbtrLKeJENVWBq2H7`) or a name
to search. Everything below is derivable from the Inspectiv API — no operator Q&A
unless a login/credential is actually needed.

## 0. Preconditions
- Portal running on `http://127.0.0.1:5000` (bb-huge default; `INSPECTIV_API_TOKEN`,
  `DEV_KEY`, `BB_HUGE_URL` all live in repo `.env`). `bb-init-workspace.py` reads
  `.env`, so no explicit `BB_HUGE_URL=` prefix is needed on this instance.
- `INSPECTIV_API_TOKEN` is set in `.env` (DRF `Token` auth). API base:
  `https://api.bounty.inspectiv.com/api`.

## 0.1 API access — the one gotcha that wastes time
The Inspectiv edge **403s requests with a default library User-Agent** (python
`urllib` is blocked). Always send a browser-like UA. Use `requests`, not `urllib`:

```python
import json, requests
tok = next(l.split("=",1)[1].strip() for l in open(".env") if l.startswith("INSPECTIV_API_TOKEN="))
h = {"Authorization": f"Token {tok}", "User-Agent": "Mozilla/5.0"}
```

(The `mcp__inspectiv__*` tools, if connected, expose the same endpoints —
`list_programs`/`get_program_scope`/`get_submission_template`/etc. Inspectiv has
no portal-side integration code; this MCP server is the only Inspectiv-specific
surface, exactly like YesWeHack/Bugcrowd/Intigriti/h1-brain.)

## 1. Find the program UUID
Given a name, search the short-list; given a UUID, skip to step 2:

```python
r = requests.get(f"{base}/programs/short-list/", headers=h,
    params={"all":"true","private":"false","favorites":"false","search":"<name>"})
# each row: uuid, company_name, title, status, payout_range
```

`company_name` is the PARENT ORG, not the program name (e.g. ftrack's company is
"Backlight"; Razer has 7 distinct listings). The program **name** is the `title`
with the trailing `(Updated M.DD)` suffix stripped. Check `bb_list_programs` for
an existing row with that name before creating — there's no re-sync step, so a
duplicate here just sits as a duplicate.

## 2. Pull full detail in ONE call
```python
d = requests.get(f"{base}/programs/{uuid}/", headers=h).json()
```
Returns: `title`, `company_name`, `status`, `payout_range`, per-severity amounts
(`critical/high/medium/low`), `active`, `frozen`, `short_description`, `color`,
`image` (logo), `submission_template`, `domains[]`, and — most importantly —
**`details`** (the full markdown policy).

**`domains[]` is NOT the real scope** — it is just the registrable domains (e.g.
`["ftrackapp.com"]` or BigCommerce's 5 apexes). The authoritative in-scope asset
table, tiers, auth categories, exclusions, and RoE all live in the **`details`**
markdown. Parse `details`, do not trust `domains[]` alone.

## 3. Read `details` for everything that changes behaviour
`details` contains these sections (markdown): Updates, About, Severity + a Tier
payout table, Severity Rating Process, Awards/Payouts, Submission Guidelines, Rules
of Engagement, Scope (asset table with **Payout Tier | Endpoint/Asset | Description
| Credentials**), Key Notes, Out of Scope (program-specific + general), Code of
Conduct. Extract, because these vary PER PROGRAM:

- **Scope asset table** — the real in-scope list, each with its tier and auth
  category (Black Box = self-signup allowed / Authenticated = request creds /
  Unauthenticated). A `*.x` row is a true wildcard; specific hosts are not.
- **RoE** — `X-Inspectiv-Tester: {username}` header is ALWAYS required. For this
  operator/machine the username is **`shulkwisec`** (fill the header concretely,
  not with the placeholder). **VPN is per-program**: some (BigCommerce) mandate the Inspectiv US VPN + a fixed source
  IP and US-only traffic; others (ftrack) have no VPN at all. Record which.
- **Self-signup** — most programs are authenticated-only (creds via
  `programs@inspectiv.com`, subject "<Program> Credentials Request"). When signup
  exists it often has strict rules (BigCommerce: on VPN, store name prefixed
  `inspectiv`, size "Large Enterprise"). Set `self_registration_allowed`
  accordingly — leave OFF when signup is VPN-gated or absent.
- **Program-specific exclusions** AND **program-specific inclusions**: some
  programs bring normally-excluded classes INTO scope (ftrack: pre-auth ATO,
  login brute-force, session fixation, subdomain takeover, username enumeration).
  Capture both directions — they invert the usual general-exclusion list.
- **Tiers** — payout table is Tier1/2/3 × severity; note which tier each asset is.

## 4. Self-host the logo (the `image` URL EXPIRES)
`image` is a signed S3 URL (`...s3.amazonaws.com/...?...&Expires=<epoch>`) that
403s after ~30 min and once the query string is stripped. **Download the bytes now
and self-host** — never store the signed URL:
```python
img = requests.get(d["image"], headers={"User-Agent":"Mozilla/5.0"}).content
open(f"app/static/logos/<slug>.png","wb").write(img)  # check md5 != other logos (shared placeholder)
```
Inspectiv logos are real brand logos (not a generic favicon), so self-hosting the
avatar is the right path — no brand-site scrape needed. Portal serves it
same-origin and it never expires.

## 5. Create the program
```
bb_create_program(
  name="<title without (Updated …)>", platform="Inspectiv", field="web",
  program_url="https://app.inspectiv.com/programs/<uuid>",
  workspace_slug="<slug>",
  scope_in="<markdown asset table + tier + RoE summary>",
  scope_out="<program-specific + general exclusions; NOTE any inverted inclusions>",
  tech_stack="[...]",
  notes="Inspectiv UUID: <uuid>\nCompany: <company_name>\nListing: <title>\nPayout range: <...>\nStatus: <...>\nBounties — critical <c>/high <h>/medium <m>/low <l>\n\n<RoE: header, VPN y/n, signup, creds email+subject, prod caveats, report reqs>")
```
`bb_create_program` has **no `logo_url` param** — set it in a follow-up
`bb_update_program` (step 6). Creating the program auto-scaffolds the *managed*
workspace at `programs/<slug>/`.

## 6. Logo + assets + context
```
bb_update_program(id=<pid>, logo_url="/static/logos/<slug>.png")
bb_batch_add_assets(<pid>, [...])   # one call, every asset from the scope table
bb_save_context(<pid>, {...})       # RoE, VPN y/n, signup rule, creds email, tiers,
                                    # report reqs, rate limit, program-specific in/out
```
Asset kinds: web host → `subdomain`/`api_host`, apex/wildcard → `domain`, Google
Play/App Store → `mobile_app` (`android:<pkg>` / `ios:<id>`), GitHub org → `repo`.
Put the tier and auth category in each asset's `notes`.

## 7. Scaffold the hand-written workspace layer — then CLEAN scope.yaml
Build four temp files from the `details` sections and pass them (don't accept the
thin scope-derived default):
```bash
python .opencode/skills/bb-huge/scripts/bb-init-workspace.py <pid> \
  --scope-file /tmp/scope.txt --out-of-scope-file /tmp/oos.txt \
  --policy-file /tmp/policy.txt --rewards-file /tmp/rewards.txt
```
**Known wart:** the script derives `scope.yaml`'s `in_scope` by splitting the
program's `scope_in` markdown line-by-line, so it dumps the whole markdown table
(headers, `|---|`, RoE prose) in as list items and leaves `out_of_scope: ["*"]`.
That is NOT usable by the scope guard. **Overwrite `scope.yaml` by hand** after the
script with clean host entries: real in-scope hosts under `in_scope`, excluded
hosts + the bare/wildcard-not-granted domains under `out_of_scope`, and
`class:`-prefixed entries for program-specific class exclusions / an
`extra_in_scope_classes` block for inverted inclusions. (See
`programs/bigcommerce/scope.yaml` and `programs/ftrack/scope.yaml` for the shape.)

## 8. Existing-report import check
Query the researcher's submissions for this program before declaring done:
```python
requests.get(f"{base}/submissions/list/", headers=h, params={"program": uuid}).json()["count"]
```
`count > 0` → ask the operator before importing (mirror each into
`programs/<slug>/reports/` + a matching `bb_create_finding`). `count == 0` → nothing
to import. (`/programs/{uuid}/published-findings/all/` 400s "access denied" for a
normal token — don't rely on it.)

## 9. Verify
- `programs/<slug>/scope.yaml` has clean host entries (not raw markdown).
- `bb-init-workspace.py --workspace programs/<slug> --check` → `OK`.
- `bb_get_program_brief(<pid>)` shows scope + assets + context + logo_url.
- `programs/<slug>/assets.generated.txt` lists every asset you just added — it's
  the DB-generated inventory mirror, regenerated on every sync; never hand-edit it.
- Logo note: the running dev server (Werkzeug) 404s `/static/logos/*` for EVERY
  program (committed logos too) — it's a dev-server static quirk, not a bad path;
  it serves correctly under waitress/prod. Don't chase it as a per-program bug.

## Per-program variance cheat-sheet (why you must read `details` every time)
| Dimension | BigCommerce | ftrack |
|---|---|---|
| VPN | Required (US, fixed source IP) | None |
| Self-signup | Yes, VPN-gated + naming rules | No — authenticated only |
| Scope breadth | Many assets + wildcards + mobile + repo | Two tenant hosts only |
| Inverted inclusions | — | pre-auth ATO, login brute-force, session fixation, subdomain takeover, username enum IN scope |
| Video PoC | Explicitly mandatory | Screenshots + full req/resp (platform default) |

## Scaling to another platform
Copy the shape in `intigriti-program-init.md` / this file: locate the program, pull
scope+rules in the fewest calls, create → assets → context → self-hosted logo →
workspace (clean scope.yaml), then the platform-specific existing-report check.
Keep one `references/<platform>-program-init.md` and link it from `core/init.md`.
