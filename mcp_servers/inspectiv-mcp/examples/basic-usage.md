# Example sessions

Ask any MCP client (opencode Code, ZCode, gemini-cli, …) with the `inspectiv`
server connected:

## 1. Verify the token and profile

> use the inspectiv whoami tool

```json
{
  "session": {"user_type": "researcher", "active": true, "email_confirmed": true},
  "profile": {"uuid": "NTLY…", "user_name": "rofes", "user_type": "researcher", "...": "..."}
}
```

## 2. Find a program by name

> list_all_programs search "chewy"

```json
{"count": 1, "programs": [{"uuid": "RBZwjFvUyBTqpkZBzcujph", "company_name": "Chewy",
  "status": "Active", "payout_range": "100 - 500", "private": false}]}
```

## 3. Pull its scope

> get_program_scope program_uuid "RBZwjFvUyBTqpkZBzcujph"

```json
{
  "domains": ["chewy.com", "chewy.net"],
  "bounties": {"critical": 500.0, "high": 250.0, "medium": 100.0, "low": 50.0, "informational": 0.0},
  "program_url": "https://app.inspectiv.com/programs/RBZwjFvUyBTqpkZBzcujph"
}
```

## 4. Export everything in bbscope format

> get_scope_bbscope_format bbp_only=true output_flags="tu"

```
# 41 scope lines from 34 programs (2 VDP/no-bounty programs skipped)
7shifts.com https://app.inspectiv.com/programs/BCEgKtLs2Df5LpbazHzKVs
chewy.com https://app.inspectiv.com/programs/RBZwjFvUyBTqpkZBzcujph
chewy.net https://app.inspectiv.com/programs/RBZwjFvUyBTqpkZBzcujph
…
```

Pipe-style usage from the CLI instead:

```bash
bbscope poll inspectiv --token "$INSPECTIV_API_TOKEN" -o tu
```

## 5. Submit a report (dry-run first)

Get the program's template and payload schema:

> get_submission_template program_uuid "BCEgKtLs2Df5LpbazHzKVs"

```json
{
  "program_uuid": "BCEgKtLs2Df5LpbazHzKVs",
  "program": "7Shifts",
  "submission_template": "# Report template …",
  "payload_schema": {
    "program_uuid": "REQUIRED — program uuid",
    "title": "REQUIRED — report title",
    "description": "…", "details": "…", "steps_to_reproduce": "…",
    "remediation": "…", "references": "…", "vulnerable_location": "…",
    "domain": "…", "vulnerability_types": "…"
  },
  "endpoint": "POST https://api.bounty.inspectiv.com/api/submissions/new/"
}
```

Preview the exact payload — **no network call, nothing is filed**:

> submit_report program_uuid "BCEgKtLs2Df5LpbazHzKVs" title "Reflected XSS in /search" vuln types ["Cross Site Scripting"] (dry_run defaults to true)

```json
{
  "dry_run": true,
  "note": "Set dry_run=false to actually submit this report to Inspectiv.",
  "endpoint": "POST https://api.bounty.inspectiv.com/api/submissions/new/",
  "payload": {
    "program_uuid": "BCEgKtLs2Df5LpbazHzKVs",
    "title": "Reflected XSS in /search",
    "vulnerability_types": ["Cross Site Scripting"]
  }
}
```

Only when you are ready, and only on purpose: call `submit_report` again with
`dry_run=false` — that **files a real report under your account** and returns the
new submission uuid.
