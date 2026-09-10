# 09 — Deployment architecture

Owner: **`deployment-architect`** (`.claude/agents/deployment-architect.md`). How bb-huge is
configured, served, containerized, kept healthy, and rolled back. Ground truth: `run.py`,
`config.py`, `Dockerfile`, `entrypoint.sh`, `docker-compose.yml`, `requirements.txt`.

## Runtime model
`run.py` builds the app via `create_app()` and serves it:
- **Production:** `waitress.serve(app, host=0.0.0.0, port=FLASK_PORT, threads=4)`.
- **Dev:** if `FLASK_DEBUG=1`, the Flask dev server with reload (templates/static auto-reload).
- `create_app()` runs `db.create_all()` **and** `run_migrations()` on every startup — migrations
  are additive and idempotent, so a fresh deploy self-initializes and an upgraded deploy
  self-migrates. No separate migrate step.

## Configuration (`config.py`, env-driven)
| Env | Purpose | Default | Notes |
|---|---|---|---|
| `SECRET_KEY` | Flask session signing | `change-me-in-production` | **warns loudly if unset** — set before deploy |
| `DEV_KEY` | The single shared auth key (UI + `X-Dev-Key`) | placeholder | set before deploy |
| `DATABASE_URL` | DB URI | `sqlite:///instance/bb_huge.db` | SQLite by default |
| `FLASK_PORT` | Listen port | `5000` | **docker sets 5500** |
| `FLASK_DEBUG` | Dev server + reload | `0` | `1` in docker-compose (dev-style stack) |
| `PROGRAMS_ROOT` | Workspaces root | `./programs` | `/app/programs` in docker |
| `HARNESS_ROOT` | Harness root | `./.claude` | `/app/.claude` (mounted read-only) in docker |
| `SESSION_COOKIE_SECURE` | HTTPS-only cookie + `https` scheme | `0` | set `1` behind TLS |
| `BB_HUGE_URL` | Base URL for `mcp_server.py` + `bb.py` | `http://127.0.0.1:5000` | **must match the real port** |

Uploads: `app/static/uploads`, 16 MB cap, extension allowlist. Sessions: 7-day lifetime, HttpOnly.

## Docker (the reference deployment)
`docker compose up -d` →
- Publishes **`5500:5500`**, sets `FLASK_PORT=5500`, `FLASK_DEBUG=1`.
- Volumes: `bb_huge_db:/app/instance` (persist DB), `bb_huge_go_local` + `bb_huge_go_path` (persist
  the recon toolkit built by `assets/scripts/bb-install-tools.sh`), and hot-reload bind-mounts of
  `./app`, `./.claude` (ro), `./programs`.
- Healthcheck: `GET http://localhost:5500/login` every 30s.
- `entrypoint.sh` starts the portal immediately and installs the recon toolkit **in the
  background** (capped `GOMAXPROCS=2 nice -19 ionice -c3` so a slow `go install` can't starve
  startup); a marker file (`~/.local/.bb-tools-installed`) prevents reinstall loops. Retry failed
  tools by hand: `docker compose exec bb-huge bash assets/scripts/bb-install-tools.sh`.
- Runs as non-root user `bbhuge`; Go toolkit lives under its home, on `PATH` unconditionally.

> `Dockerfile` `EXPOSE 5000` is cosmetic/stale — published ports come from compose (`5500:5500`),
> so it doesn't affect reachability. Fixing it to 5500 is a good small cleanup task.

## Port truth (memorize — this is the #1 gotcha)
- **In docker: `:5500`.** Set `BB_HUGE_URL=http://127.0.0.1:5500` and `DEV_KEY` for `mcp_server.py`
  and every `bb-*.py` script, or they 404 against the wrong port.
- **Bare `python run.py` with `.env.example`: `:5000`** (both `FLASK_PORT` and `BB_HUGE_URL` default
  to 5000 there). Keep them consistent.
- `bb-init-workspace.py` defaults to `:5000` — pass `BB_HUGE_URL=:5500` + `DEV_KEY` in the
  subprocess env when the portal is dockerized. See [12-troubleshooting.md](12-troubleshooting.md).

## Deploy checklist
1. `.env` has real `SECRET_KEY` + `DEV_KEY` (config warns if not).
2. Choose port; make `FLASK_PORT` and `BB_HUGE_URL` agree.
3. `docker compose up -d --build` (or `pip install -r requirements.txt && python run.py`).
4. Confirm healthy: `GET /login` 200; `docker compose ps` healthy.
5. Smoke: `curl -H "X-Dev-Key: $DEV_KEY" localhost:<port>/api/v1/programs`.
6. DB persists in the `bb_huge_db` volume — **`docker compose down -v` destroys it.**

## Rollback & recovery
- Code: redeploy the previous image/revision; migrations are additive so a rollback of code against
  a forward-migrated DB is safe as long as the removed code didn't require a dropped column (it
  never drops — additive only).
- Data: the DB volume survives `down`/`up`; back it up before risky changes
  (`docker compose cp` the SQLite file out of the `instance` volume).
- Interrupted work: stale `claimed_by`/`claimed_at` on records + `ReconJob` rows are recovered
  idempotently by the worker ([07-sdk-harness.md](07-sdk-harness.md)); releasing a claim returns the
  item to the queue.

## Scaling posture (ponytail)
One waitress process + SQLite (WAL) + HTTP polling is the intended shape. Add Postgres, Redis,
Celery, WebSockets, or multi-host session storage **only** when a measured limit forces it — not
speculatively. See [AUTOMATION_ROADMAP.md](../AUTOMATION_ROADMAP.md) §2/§4.
