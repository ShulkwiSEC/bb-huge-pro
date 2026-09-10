# 12 — Troubleshooting: symptom → cause → fix

The known failure modes, most-hit first. Debugging technique (logs, tracing, DB inspection) is in
[11-debugging.md](11-debugging.md).

| Symptom | Cause | Fix |
|---|---|---|
| MCP tools / `bb-*.py` scripts **404** everything | `BB_HUGE_URL` points at the wrong port. Docker runs **:5500**; `.env.example` defaults to **:5000** | Set `BB_HUGE_URL=http://127.0.0.1:5500` (docker) or `:5000` (bare) so it matches `FLASK_PORT`. See [09](09-deployment.md) port truth |
| `bb-init-workspace.py` 404s | It defaults to `:5000` | Pass `BB_HUGE_URL=:5500` **and** `DEV_KEY` in the subprocess env |
| API returns 401 / empty on every call | Missing/wrong `DEV_KEY` (or `X-Dev-Key` header not sent) | Set `DEV_KEY`; send `X-Dev-Key: $DEV_KEY` (or `?dev_key=`) |
| `.bb-hunt-progress` got wiped after a program edit | A program **PATCH clobbers** `.bb-hunt-progress` | Back it up before `bb_update_program`; restore after |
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
| MCP tool "available but Claude never calls it" | Not auto-approved | Add `mcp__bb-huge__*` (or the specific tool) to `allowedTools`; permission modes alone don't approve MCP tools |
| Healthcheck failing in docker | App not listening on 5500 | Confirm `FLASK_PORT=5500` in compose; `GET /login` should be 200 |
| Subagents spawn too aggressively / cost spikes | Opus over-delegates | Set `maxBudgetUsd`, `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS`, `..._MAX_SUBAGENT_SPAWN_DEPTH`; add the delegation instruction ([../sdk-references/claude-agent-sdk.md](../sdk-references/claude-agent-sdk.md) §4) |
| `graphify query` returns nothing for a note you wrote | Graph not rebuilt | `memory/rebuild.sh`; re-query. Never hand-edit `graphify-out/` |
| Stale claimed work never releases | A specialist failed without releasing | `bb_release_work_item`; the worker recovers stale `claimed_by`/`claimed_at` idempotently |

## When it's none of these
1. Which surface? UI (session-authed) vs API/MCP (`X-Dev-Key`) — they're independent.
2. Reproduce with `curl` the way the bridge does ([11](11-debugging.md)). curl works but MCP
   doesn't → wrapper/env. curl fails too → API/DB.
3. Read `mcp_server.log` + Flask stdout for the exact tool/route/traceback.
4. If it's a bug, fix the **root cause** (grep every caller before editing), add a regression test,
   then follow the [08](08-development-lifecycle.md) gate.
