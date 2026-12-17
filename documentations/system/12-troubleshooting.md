---
title: "12 — Troubleshooting: symptom → cause → fix"
tags:
  - Operations
---

# 12 — Troubleshooting: symptom → cause → fix

The known failure modes, most-hit first. Debugging technique (logs, tracing, DB inspection) is in
[11-debugging.md](11-debugging.md).

| Symptom | Cause | Fix |
|---|---|---|
| Doctor says `opencode_mcp: missing_or_mismatched` | opencode user config has no matching project bridge | Run `python scripts/harness_doctor.py --install-opencode-mcp`; it refuses conflicts. Roll back with `--remove-opencode-mcp` |
| Harness sync `--check` reports missing/stale/changed files | A generated tree drifted from canonical `.opencode/` | Run both sync scripts without `--check`, then check again; do not hand-edit generated files |
| OpenCode reports no `bb-huge` MCP from a workspace | Workspace lacks the managed `.opencode` link or launch is outside the project | Re-run program workspace creation/update, then `opencode mcp list` from the workspace |
| MCP tools / `bb-*.py` scripts **404** everything | `BB_HUGE_URL` points at the wrong port. Docker runs **:5500**; `.env.example` defaults to **:5000** | Set `BB_HUGE_URL=http://127.0.0.1:5500` (docker) or `:5000` (bare) so it matches `FLASK_PORT`. See [09](09-deployment.md) port truth |
| `bb-init-workspace.py` 404s | It defaults to `:5000` | Pass `BB_HUGE_URL=:5500` **and** `DEV_KEY` in the subprocess env |
| API returns 401 / empty on every call | Missing/wrong `DEV_KEY` (or `X-Dev-Key` header not sent) | Set `DEV_KEY`; send `X-Dev-Key: $DEV_KEY` (or `?dev_key=`) |
| `PROGRESS.md` is missing | Workspace initialization did not finish or the file was removed | Refresh the program workspace; migration seeds the current goal from legacy progress when available |
| `bb-context assemble` rejects its budget | The task and required Current Work State exceed the approximate token limit | Shorten stale details in `PROGRESS.md`, reduce selected source excerpts, or raise the budget below the model limit |
| Workspace files land in the wrong place | Used `programs/workspaces/<slug>/` | It's `programs/<slug>/` — the portal auto-creates it |
| MCP client disconnects / "protocol error" | Something wrote to **stdout** in `mcp_server.py` (a `print`) | Use the `logging` module → `mcp_server.log` only; never `print()` |
| A new column reads as missing / `no such column` | Added to `models.py` but no migration | Add a migration function in `app/migrations.py` (additive; runs on startup). `db.create_all()` won't alter existing tables |
| Config warns "SECRET_KEY not set — using placeholder" | Env not loaded | Copy `.env.example`→`.env`, set real `SECRET_KEY` + `DEV_KEY` before deploy |
| Recon-agent scans forever / hammers a target | Over-scanning (rate-escalating reruns) | Cap nuclei to **one pass**; no escalating reruns (recon-agent rule). Kill + re-dispatch with intensity bound |
| Auth-hunting fork can't resume the session | Login wasn't persisted | Call `bb_save_session` right after login so the next fork resumes |
| Flagyard/Tuwaiq registration flaky | Auth runs through Tuwaiq Keycloak (`sso.tuwaiq.edu.sa`); curl registration unreliable | Check for an existing session first before re-registering |
| Program logo is the generic platform default | Init used a favicon/expiring avatar | Set a real self-hosted brand logo under `app/static/logos/<slug>`; scrape the site if the platform avatar is the shared default |
| Recon toolkit missing in docker | Background install still running or a tool failed | `docker compose exec bb-huge cat ~/.local/bb-install-tools.log`; re-run `assets/scripts/bb-install-tools.sh` |
| DB empty after `docker compose down -v` | `-v` destroys the `bb_huge_db` volume | Don't use `-v` to stop; back up the SQLite file first ([09](09-deployment.md)) |
| MCP tool is available but never called | Provider permission does not approve it | Inspect the active provider policy; for opencode add `mcp__bb-huge__*` (or the specific tool) to `allowedTools` |
| Healthcheck failing in docker | App not listening on 5500 | Confirm `FLASK_PORT=5500` in compose; `GET /login` should be 200 |
| `graphify query` returns nothing for a note you wrote | Graph not rebuilt | `memory/rebuild.sh`; re-query. Never hand-edit `graphify-out/` |
| Stale claimed work never releases | A session ended without releasing | `bb_release_work_item`, or `POST /api/v1/work-queue/recover` for stale claims |

## When it's none of these
1. Which surface? UI (session-authed) vs API/MCP (`X-Dev-Key`) — they're independent.
2. Reproduce with `curl` the way the bridge does ([11](11-debugging.md)). curl works but MCP
   doesn't → wrapper/env. curl fails too → API/DB.
3. Read `mcp_server.log` + Flask stdout for the exact tool/route/traceback.
4. If it's a bug, fix the **root cause** (grep every caller before editing), add a regression test,
   then follow the [08](08-development-lifecycle.md) gate.
