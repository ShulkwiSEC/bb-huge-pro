# 01 — Architecture: how everything works

Status: current, with forward-looking parts marked **[design]**. Verify against code; update when
an ownership boundary changes. This is the whole-system view; smaller units are in
[04-components.md](04-components.md).

## The three things, wired over MCP

```text
        ┌─────────────────────────────────────────────────────────────┐
        │  AGENT (Claude Code / Codex / OpenCode) — the hunter          │
        │  persona + SOPs from .claude/skills/bb-huge/SKILL.md          │
        └───────────────┬───────────────────────────────────────────────┘
                        │ MCP tool calls  (bb_create_finding, bb_get_program_brief, …)
                        ▼
        ┌─────────────────────────────────────────────────────────────┐
        │  mcp_server.py  — stdio MCP bridge (no business logic)        │
        │  each tool = thin wrapper → REST call with X-Dev-Key          │
        └───────────────┬───────────────────────────────────────────────┘
                        │ HTTP  /api/v1/*   (X-Dev-Key)
                        ▼
        ┌─────────────────────────────────────────────────────────────┐
        │  PORTAL (Flask + SQLAlchemy + SQLite)                          │
        │  app/routes/api.py  ← the REST API the bridge talks to        │
        │  app/routes/{auth,findings,programs,settings}.py ← web UI      │
        │  app/models.py (11 models)  app/migrations.py  app/utils.py   │
        └───────────────┬───────────────────────────────────────────────┘
                        │
              instance/ (SQLite, source of truth)   programs/<slug>/ (workspaces + continuity)
                        │
        ┌───────────────┴───────────────────────────────────────────────┐
        │  MEMORY VAULT  memory/ (Obsidian) + graphify-out/graph.json     │
        │  durable knowledge; query the graph, don't dump files          │
        └─────────────────────────────────────────────────────────────┘
```

1. **Portal** (`app/`) — Flask app factory `create_app()` in `app/__init__.py`. Registers
   blueprints, runs `db.create_all()` + `run_migrations()` on every startup, injects sidebar
   stats via a `context_processor`. Owns all durable structured state.
2. **Skill layer** (`.claude/skills/bb-huge/`) — `SKILL.md` (persona + SOP-0…SOP-6) plus
   lazy-loaded `references/*.md`. Loaded into an agent's context; changes agent *behavior*, not
   the portal. The field-dispatch table (`web`/`mobile`/`binary`/`source_code`) picks which
   methodology/report reference loads.
3. **Bridge** (`mcp_server.py`) — stdio transport, logs only to `mcp_server.log` (never stdout —
   MCP clients treat non-JSON stdout as a protocol error). Every tool is a thin
   `api_get/post/patch/put/delete` wrapper against `BB_HUGE_URL` with `DEV_KEY`. No DB access, no
   logic. If `app/routes/api.py` changes shape, the matching tool wrapper must change too.

## Authentication (one shared key, not accounts)
- Web UI: session cookie via `/login`, `dev_key` compared in `app/routes/auth.py`, `login_required` on UI routes.
- REST API: `X-Dev-Key` header (or `?dev_key=`) checked at the top of `app/routes/api.py`, required on every `/api/v1/*`.
- The MCP bridge uses only the REST path; UI routes are never used by agents.

## The signal pipeline (why findings aren't the only unit)
```text
Observation (raw signal) ──promote──► Hypothesis (candidate) ──promote──► Finding (confirmed)
```
Each promoted record back-references its origin, so a Finding traces to its Hypothesis, its
Observation, and any linked EvidenceRecord. **Programs** own Assets; Assets own Endpoints;
ReconEntry rows hang off a Program. A Finding's `field` (`web`/`mobile`/`binary`/`source_code`)
changes which references the skill layer loads. See [04-components.md](04-components.md) for the
full model and the **prioritization gap** (Observations lack a `priority` field — the one real
schema gap; see [06](06-goals-and-prompts.md)).

## Orchestration model (lead + specialists)
The top session is the **lead orchestrator**: it routes work, claims queue items, reviews
specialist output, owns operator questions, and writes the final summary. Specialists (registered
in `.claude/coordinators.json`) do the focused work and return an evidence-backed handoff:

| Specialist | Owns |
|---|---|
| `recon-agent` | In-scope discovery / attack-surface inventory |
| `identity-manager` | Self-register + maintain authenticated access (the only account-mutating agent) |
| `validator` | Evidence + policy validation of a hypothesis |
| `chain-builder` | Proof-driven chaining of a confirmed primitive |
| `web3-auditor` | In-scope smart-contract analysis |
| `report-writer` | Final triage, safe repro, drafts, lifecycle verdict, submission-ready rewrite |

Rules that bind this: `.claude/rules/{orchestration,handoffs,operator-questions,reporting,memory,scriptkid}.md`.
Ownership invariants: one item → one primary owner; helpers can't spawn children, claim work, mutate
lifecycle, or submit; external submission always needs the operator. Full detail in [03-workflows.md](03-workflows.md).

## The autonomous layer **[design]**
Per [AUTOMATION_ROADMAP.md](../AUTOMATION_ROADMAP.md): one SDK agent loop per active program, the
program workspace as `cwd`, the bb-huge MCP server passed explicitly, the SDK session ID stored
against the program and resumed after restarts. `.bb-hunt-progress` is the portable semantic
checkpoint; `.bb-hunt-progress.jsonl` the sanitized evidence ledger. The loop is driven by:
- **Goals** — a per-program long/short-term goal stack ([06](06-goals-and-prompts.md)).
- **A dynamically assembled system prompt** — built per hunt from field/techstack → role →
  coordinator + preloaded skills + harness namespace ([06](06-goals-and-prompts.md)).
- **Hooks** — `PreToolUse` denies out-of-scope targets and unapproved submission; `Stop` runs the
  memory checkpoint. Modeled on `oh-my-ctf` (see [sdk-references/oh-my-ctf-prior-art.md](../sdk-references/oh-my-ctf-prior-art.md)).

## Source-of-truth rule (load-bearing)
Structured facts live in the **portal DB**; durable knowledge lives in the **memory vault**;
per-program continuity lives in `programs/<slug>/.bb-hunt-progress(.jsonl)`. **Nothing important
lives only in chat or only in an SDK transcript** — the transcript compacts and is host-local.

## Runtime & deployment (summary; full in [09](09-deployment.md))
`run.py` → `create_app()` served by **waitress** (prod) or the Flask dev server when
`FLASK_DEBUG=1`. `config.py` reads env. Docker: `docker compose up -d` (**:5500**, hot-reload
mounts, persisted DB + Go-toolkit volumes, `/login` healthcheck). Note the **:5000 vs :5500**
discrepancy between `.env.example` and docker-compose — see [12-troubleshooting.md](12-troubleshooting.md).
