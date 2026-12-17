---
title: "11 — Debugging: where to look, how to trace"
tags:
  - Operations
---

# 11 — Debugging: where to look, how to trace

Owner (for system issues): `deployment-architect` / `dev-lifecycle-architect`. This is the "trace a
problem to its source" guide; symptom→fix tables are in [12-troubleshooting.md](12-troubleshooting.md).

## The logs (know these three)
| Log | What's in it | How to read |
|---|---|---|
| `mcp_server.log` | **Every** MCP tool call + its REST result. The bridge logs here only (never stdout — non-JSON stdout breaks the MCP client). | `tail -f mcp_server.log`; grep a tool name |
| waitress / Flask stdout | HTTP requests, tracebacks, `config.py` warnings for unset `SECRET_KEY`/`DEV_KEY` | container logs / terminal |
| `~/.local/bb-install-tools.log` (docker) | Recon toolkit background install | `docker compose exec bb-huge cat ~/.local/bb-install-tools.log` |

## Trace a request end to end
```text
agent tool call  ─►  mcp_server.log (which bb_ tool, args, status)
      │
      ▼
REST /api/v1/...  ─►  Flask stdout (route, status, traceback)
      │
      ▼
DB row  ─►  inspect SQLite directly (below)
```

## Inspect the database
```bash
# bare
sqlite3 instance/bb_huge.db '.tables'
sqlite3 instance/bb_huge.db 'select id,status,priority from observations order by id desc limit 20;'
# docker (DB is in the volume)
docker compose exec bb-huge sqlite3 /app/instance/bb_huge.db '.schema observations'
```
Confirm a migration ran: check the column exists (`.schema <table>`). Migrations run on every
`create_app()`; if a column is missing, the migration function wasn't added/registered
([10-upgrading.md](10-upgrading.md)).

## Reproduce an API call the way the bridge does
```bash
curl -s -H "X-Dev-Key: $DEV_KEY" http://127.0.0.1:$PORT/api/v1/programs | jq .
curl -s -X POST -H "X-Dev-Key: $DEV_KEY" -H 'Content-Type: application/json' \
     -d '{"program_id":1,"title":"t","summary":"s"}' \
     http://127.0.0.1:$PORT/api/v1/observations | jq .
```
If curl works but the MCP tool doesn't, the bug is in the wrapper (`mcp_server.py`) or
`BB_HUGE_URL`/`DEV_KEY` env. If curl fails too, it's the API/DB.

## Debug an MCP tool specifically
- Run `python scripts/harness_doctor.py --json` first. It distinguishes a
  missing CLI, generated drift, missing/mismatched opencode MCP config, and an
  unavailable portal without printing secret values.
- 404 → almost always wrong `BB_HUGE_URL` port ([09](09-deployment.md) port truth) or a route that
  changed shape without the wrapper being updated.
- 401/empty → missing/wrong `DEV_KEY`.
- Protocol drop in the client → something printed to stdout in `mcp_server.py`; use `logging` only.
- opencode tool "available but never called" → not in `allowedTools`
  (`mcp__bb-huge__*`). opencode uses `opencode mcp list`; OpenCode uses
  `opencode mcp list`.

## Debug the web UI vs the agent path
They're separate: UI routes (`findings.py`/`programs.py`) are session-authed; agents never use
them. A UI bug is not an agent bug and vice versa — check which surface the report is about first
(the ponytail root-cause rule: grep every caller of the function before editing).

## Current work & memory
- Program execution state: `programs/<slug>/PROGRESS.md` (readable compact summary).
- Context packet: `bb-context assemble --task "<next action>" --token-budget <N>` plus explicit
  Portal/Memory source files. It filters and ranks retrieved excerpts; it does not fetch records.
- Recall failing? `graphify query` a differently-worded phrase; if a note doesn't resolve, the graph
  wasn't rebuilt (`memory/rebuild.sh`).

## Turn on more signal
Use `FLASK_DEBUG=1` for tracebacks and reload, and tail `mcp_server.log` while reproducing the
same request with `curl`.
