---
name: inspectiv-bugbounty
description: "Work the Inspectiv bug bounty platform: discover programs, pull scopes, export recon targets, draft reports from program templates, and submit reports (dry-run by default)."
version: 1.0.0
author: Yousef Mohammed
license: MIT
platforms: [macos, linux, windows]
metadata:
  hermes:
    tags: [Bug-Bounty, Recon, Security, Inspectiv, MCP]
    related_skills: []
---

# Inspectiv Bug Bounty

Drive the Inspectiv researcher platform (api.bounty.inspectiv.com) through the
`inspectiv` MCP server. All tools are registered with the `mcp_inspectiv_`
prefix.

## When to Use

- The user mentions Inspectiv, a specific Inspectiv program, or wants new bug bounty targets
- You need authoritative in-scope domains for recon or target lists
- The user wants to check submissions, payout balance, or file a report on Inspectiv

## Tool Map

| Registered name | Purpose |
|---|---|
| `mcp_inspectiv_whoami` | Verify the API token; researcher profile |
| `mcp_inspectiv_list_programs` | One page (25/page) of programs + pagination meta |
| `mcp_inspectiv_list_all_programs` | Every program, auto-paginated |
| `mcp_inspectiv_get_program_details` | Full detail: scope domains, bounty table, policy markdown |
| `mcp_inspectiv_get_program_scope` | Concise scope view (domains, bounties, program URL) |
| `mcp_inspectiv_get_scope_bbscope_format` | bbscope-style export, one line per in-scope target |
| `mcp_inspectiv_list_submissions` | Your filed submissions |
| `mcp_inspectiv_get_submission_template` | A program's report template + exact payload schema |
| `mcp_inspectiv_submit_report` | Submit a report — DRY-RUN BY DEFAULT |
| `mcp_inspectiv_get_payout_summary` | Inspectiv Bank balance |
| `mcp_inspectiv_call_custom_endpoint` | Safe GET pass-through for other endpoints |

## Workflows

### 1. Program discovery
1. `mcp_inspectiv_whoami` — confirm the token works before anything else.
2. `mcp_inspectiv_list_all_programs` (optionally `search="<company>"`).
3. `mcp_inspectiv_get_program_scope` for the interesting UUIDs — this returns
   `domains[]`, the bounty table, and the program URL.

### 2. Recon target export
`mcp_inspectiv_get_scope_bbscope_format` with `output_flags="tu"` (target +
program URL) or `"tdu"`, `bbp_only=true` to skip unpaid VDP programs. Output is
one line per in-scope domain — hand it to subdomain enumeration or save to a
targets file. Equivalent CLI: `bbscope poll inspectiv -t "$INSPECTIV_API_TOKEN" -b -o tu`.

### 3. Report submission (SAFETY-CRITICAL)
1. `mcp_inspectiv_get_submission_template(program_uuid)` — read the program's
   `submission_template` markdown and mirror its section structure.
2. Build the payload: `program_uuid` + `title` required; optional `description`,
   `details`, `steps_to_reproduce`, `remediation`, `references`,
   `vulnerable_location`, `domain`, `vulnerability_types`.
3. **Always call `submit_report` with `dry_run=true` first** and show the user
   the returned payload.
4. Only send `dry_run=false` after the user has EXPLICITLY confirmed the
   submission in this conversation. A real submit files a report under the
   user's Inspectiv account with real triage consequences — never guess, never
   auto-submit, never treat a stale "yes" as approval for a new report.
5. After a real submit, report back the submission UUID and suggest checking
   `mcp_inspectiv_list_submissions` later for status changes.

### 4. Status check
`mcp_inspectiv_list_submissions` for filed reports, `mcp_inspectiv_get_payout_summary`
for balance/pending payouts.

## Rules

- Stay under ~7 requests/second; the server already rate-limits paginated walks.
- The token lives in `~/.hermes/.env` (`INSPECTIV_API_TOKEN`). Never print,
  copy, or transmit it; `whoami` output is already scrubbed.
- Read-only exploration needs no confirmation; report submission always does.
- Company-side endpoints (findings/payments/jira) reject researcher tokens with
  400 "Access denied" — that's expected, not a bug.
