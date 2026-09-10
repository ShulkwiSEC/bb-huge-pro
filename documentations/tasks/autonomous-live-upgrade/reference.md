# Reference — what exists, what to build, where the truth is

The implementing agent's technical map. This does **not** re-explain the design — it points at it and
records the boundaries and decisions the build must honor.

## Design sources (read, don't re-derive)
| Topic | Doc |
|---|---|
| Whole-system architecture | `documentations/system/01-architecture.md` |
| Lifecycles (5) | `documentations/system/02-lifecycles.md` |
| Workflows (biggest→smallest) | `documentations/system/03-workflows.md` |
| Data model / packages / MCP catalog | `documentations/system/04-components.md` |
| Memory (+ cognitive-purpose upgrade) | `documentations/system/05-memory.md` |
| Goals + dynamic prompt assembly | `documentations/system/06-goals-and-prompts.md` |
| SDK harness + autonomous worker + hooks | `documentations/system/07-sdk-harness.md` |
| Dev lifecycle (the build gate) | `documentations/system/08-development-lifecycle.md` |
| Deployment | `documentations/system/09-deployment.md` |
| UX (dual-audience) | `documentations/system/14-ux-and-interfaces.md` |
| SDK APIs | `documentations/sdk-references/{claude-agent-sdk,codex-sdk,opencode-sdk}.md` |
| Prior art (the CTF version) | `documentations/sdk-references/oh-my-ctf-prior-art.md` + `/data/Work/oh-my-ctf` |
| The autonomy roadmap | `documentations/AUTOMATION_ROADMAP.md` |

## What already exists (build on it, don't rebuild)
- **Portal**: Flask app factory `create_app()`, 18 models (`app/models.py`), additive migrations
  (`app/migrations.py`, run on startup), ~45 REST endpoints (`app/routes/api.py`, `X-Dev-Key`),
  web UI (`app/routes/{findings,programs,settings,auth}.py`), templates
  (`dashboard/findings/programs/recon/inbox/settings`).
- **MCP bridge**: `mcp_server.py` (~77 thin tools, logs to `mcp_server.log`).
- **Signal pipeline**: Observation→Hypothesis→Finding + Assets/Endpoints/ReconEntry.
- **Identity subsystem**: self-register + session capture (see `documentations/identity-subsystem/`).
- **Orchestration**: lead + specialists (`.claude/agents/`, `.claude/coordinators.json`,
  `.claude/rules/*`).
- **Build/UX agents**: `dev-lifecycle-architect`, `deployment-architect`, `ux-lead`,
  `ux-web-architect`, `ux-cli-architect`.
- **CLI/scripts**: `.claude/skills/bb-huge/scripts/bb.py` + `bb-*.py`.
- **Deploy**: `run.py` (waitress/Flask), `Dockerfile`, `entrypoint.sh`, `docker-compose.yml` (**:5500**).
- **Platform tooling**: `bbsa` CLI/MCP for bugbounty.sa; HackerOne markdown reference.

## What to build (net-new, by phase → see short-term-goals.md)
- `Observation.priority`+`rationale` (Phase 0).
- Per-program goal-stack files + dynamic prompt assembler (Phase 0/1).
- `AgentRuntime` + per-program SDK session + hooks + controls + ceilings (Phase 1).
- agent-session + runtime-event tables + ordered replayable activity + recovery (Phase 2).
- The live web console + CLI console (Phases 3–4, `console-spec.md`).
- Report draft/rewrite + operator-gated submit/save (Phase 5).
- Provider adapters + harness sync scripts (Phase 6, optional).
- Reasoning evaluator + benchmark matrix (Phase 7).
- Cognitive-purpose memory re-cut + retention enforcement (Phase 8).

## Ownership boundaries the build must not cross (from doc 01)
- `mcp_server.py` = **thin wrappers only**, no logic; one tool ↔ one REST endpoint.
- Persistence lives in `app/models.py`/`api.py`, never in the web UI/console layer.
- Migrations are **additive-only** (rollback contract depends on it).
- UI/console routes are session-authed; agents use the REST/MCP path — never merge the two data
  paths (dual-audience: same data, two renderings).
- The console renders from the activity stream + API; it is not a second store.
- Canonical harness = `.claude/`; `.codex/`/`.opencode/` are generated.

## Design decisions already made (don't relitigate)
- **Portal DB + continuity = source of truth; SDK session = disposable.** Don't depend on the
  transcript for recovery (it compacts, it's host-local).
- **Claude Agent SDK is the reference backend.** Codex/OpenCode are adapters behind a shared runtime,
  generated harnesses — added only if enabled.
- **Priority ≠ confidence.** Add `priority` as a new axis; keep `confidence`.
- **Auth is a precondition + unlocked hypothesis categories**, not a separate lifecycle.
- **One doc/memory root** (`documentations/`, `memory/`). Extend, never fork.
- **Transport (locked, plan-review G5):** **SSE** for the server→client activity stream +
  REST `POST /api/control/*` for steering. No WebSocket/async-server dependency unless a measured
  low-latency-bidi need appears. `?after=<seq>` cursor + reconnect/replay works over SSE.
- **SQLite (locked, G3):** WAL + short-lived connections; one writer path per worker (the event
  append); bump waitress `threads` for concurrent streams + a per-host console-connection budget.
  Postgres only on a measured lock-contention limit.
- **Secrets (locked, G2):** SDK/platform keys from **environment only** — never DB, argv, logs, or
  commits. Target creds/sessions in `Credential`/`AuthSession`, label-scoped, redacted everywhere.
- **Cost (locked, G4):** per-program `maxBudgetUsd` (with a default) **and** a global spend ceiling
  checked before a turn; alerts at 50/80/100%.
- **Events (locked, G6):** bounded replay window; prune/roll older events to a compact summary /
  the `.jsonl` ledger.
- Don't add Redis/Celery/WebSocket-cluster/Postgres before a measured limit (ponytail).

## Environment gotchas (from doc 12)
- Port: docker **:5500**, bare **:5000**; `BB_HUGE_URL` must match or everything 404s.
- Program PATCH clobbers `.bb-hunt-progress` — back it up.
- Never `print()` in `mcp_server.py` (breaks the MCP client) — use `logging`.
- A missing column means a migration wasn't added — additive migration required.

## Definition of done
See [definition-of-done.md](definition-of-done.md) for the final checklist and
[long-term-goal.md](long-term-goal.md) for the completion gates. Both must be fully proven.
