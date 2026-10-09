# Inspectiv Bug Bounty Platform — MCP Server

A [Model Context Protocol](https://modelcontextprotocol.io) server for the
**Inspectiv** bug bounty platform. It wraps the researcher API at
`https://api.bounty.inspectiv.com/api` (the backend behind https://app.inspectiv.com)
so any MCP client can list programs, pull scopes, check submissions and payouts,
export scopes in [bbscope](https://github.com/sw33tLie/bbscope) format — and,
opt-in only, submit a report. Every tool is read-only except `submit_report`,
which is **dry-run by default** and only files a real report when you explicitly
pass `dry_run=false`.

All endpoints were mapped from the `app.inspectiv.com` SPA webpack bundles and
verified live with a researcher token (2026-10).

## Getting your API token

1. Sign in at https://app.inspectiv.com
2. Open **Settings → API Token** in the researcher dashboard
3. Copy the token — it is sent as `Authorization: Token <token>` (DRF token auth)

## Setup

```bash
# token never lives in a tracked file — use the repo .env (gitignored)
echo 'INSPECTIV_API_TOKEN=yourtoken' >> ../../.env

# via the repo launcher (matches every harness):
../../scripts/run_platform_mcp.py inspectiv
```

Standalone (any MCP client config):

```json
{
  "mcpServers": {
    "inspectiv": {
      "command": "uv", "args": [
        "run", "--no-project",
        "--with", "mcp<2", "--with", "httpx", "--with", "pydantic",
        "python", "mcp_servers/inspectiv-mcp/server.py"
      ],
      "env": { "INSPECTIV_API_TOKEN": "yourtoken" }
    }
  }
}
```

## Tools

| Tool | What it does |
|---|---|
| `whoami` | Token validity + researcher profile |
| `list_programs` | One page (25/page) of the program short-list + pagination meta |
| `list_all_programs` | Auto-paginated compact list of every program you can see |
| `get_program_details` | Full program JSON: scope, bounty table, policy, HoF |
| `get_program_scope` | Concise scope view: domains, bounties, status, program URL |
| `get_scope_bbscope_format` | **bbscope-style export** — one line per in-scope target (`-o tdu` flags, `bbp_only`, delimiter) |
| `list_submissions` | Your report submissions (list / default / kanban views) |
| `get_submission_template` | A program's report template (markdown) + the exact `submissions/new/` payload schema |
| `submit_report` | **Submit a report** to a program (`program_uuid` + `title` required). **Dry-run by default** — returns the exact payload without sending. `dry_run=false` **files a real report under your account**. |
| `get_payout_summary` | Inspectiv Bank balance + pending transactions |
| `call_custom_endpoint` | Safe pass-through for any other GET endpoint |

## Mapped endpoints (verified)

| Endpoint | Purpose |
|---|---|
| `GET /api/accounts/profile/` | Researcher profile (uuid, username, socials, picture) |
| `GET /api/accounts/user` | Session check — echoes token validity, `user_type`, `active` |
| `GET /api/programs/short-list/?page=&search=&all=&private=&favorites=` | Paginated program list (25/page; DRF `next/previous/count/total_pages/results`) |
| `GET /api/programs/{uuid}/` | Program detail: **`domains[]` (in-scope targets)**, bounty table (`critical/high/medium/low/informational`), `details` policy markdown, `submission_template`, `hall_of_fame`, `payout_display` |
| `GET /api/programs/{uuid}/published-findings/all/` | Disclosed findings (only when the program publishes them) |
| `GET /api/submissions/` · `/list/` · `/kanban-list/` | Your submissions (paginated) |
| `POST /api/submissions/new/` | **Create a report.** JSON body; `program_uuid` + `title` required, optional `description`/`details`/`steps_to_reproduce`/`remediation`/`references`/`vulnerable_location`/`domain`/`vulnerability_types` (list). No researcher-facing vuln-type catalog is exposed, so `vulnerability_types` is optional/free-form. Invalid payloads return a generic `400 {"error": "Sorry, we're not able to process this request at this time."}` |
| `GET /api/bank/user/{user_uuid}/` | Payout summary: balance, earliest pending transaction |

Endpoints that exist in the SPA but are **company-side** (a researcher token gets
`400 Access denied`): `findings/*`, `payments/*`, `reporting/*`, `threads/*`,
`jira/*`, `client-integrations/*`, `bank/program/{uuid}/`.

Unauthenticated requests to any endpoint return `401`.

### Response shapes (key fields)

Program short-list item:
```json
{
  "uuid": "BCEgKtLs2Df5LpbazHzKVs",
  "title": "7Shifts (Updated 7.15)",
  "company_name": "7Shifts",
  "short_description": "…",
  "status": "Active",
  "active": true, "frozen": false, "private": false,
  "payout_range": "0 - 500"
}
```

Program detail adds: `domains: ["7shifts.com", …]`, `critical: 500.0`,
`high: 250.0`, `medium: 100.0`, `low: 50.0`, `informational: 0.0`,
`details: "# Program Updates …"` (markdown policy).

## bbscope integration

The same API is wired into a patched **bbscope v2** build:

```bash
bbscope poll inspectiv --token "$INSPECTIV_API_TOKEN" --db -o tu
```

The upstream-ready patch lives in [`bbscope-inspectiv.patch`](bbscope-inspectiv.patch)
(adds `pkg/platforms/inspectiv/poller.go` + `cmd/poll_inspectiv.go` to
github.com/sw33tLie/bbscope — apply with `git apply` and `go build`). The
operator's `~/go/bin/bbscope` is already this patched build; the stock v2 binary
is kept at `~/go/bin/bbscope.stock-v2-backup`.

or through this MCP:

```
get_scope_bbscope_format(bbp_only=true, output_flags="tdu")
```

## Hermes Agent integration

Run this server inside [Hermes Agent](https://hermes-agent.nousresearch.com) —
one command wires up the MCP server (`mcp_inspectiv_*` tools in chat /
Telegram / Discord / scheduled jobs), the `inspectiv-bugbounty` skill, and the
token:

```bash
./hermes/setup-hermes.sh     # idempotent; details in hermes/README-HERMES.md
```

## Notes

- Read-only except `submit_report`: `call_custom_endpoint` refuses non-GET verbs
  and `submit_report` does not touch the network unless `dry_run=false`.
- Sequential requests with a 150 ms delay — stays under 7 req/s.
- `INSPECTIV_API_BASE` overrides the API base URL (defaults to
  `https://api.bounty.inspectiv.com/api`).
