---
title: "01 — Architecture: how everything works"
tags:
  - Architecture
---

# 01 — Architecture: how everything works

Status: current. Verify against code; update when an ownership boundary changes. This is the whole-system view; smaller units are in
[04-components.md](04-components.md).

## The three things, wired over MCP

```text
        ┌─────────────────────────────────────────────────────────────┐
        │  AGENT (opencode Code / opencode / OpenCode) — the hunter          │
        │  provider harness generated from canonical .opencode/           │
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
        │  app/models.py + app/services/vuln_eval.py + migrations/utilities      │
        └───────────────┬───────────────────────────────────────────────┘
                        │
              instance/ (SQLite, source of truth)   programs/<slug>/ (workspace + PROGRESS.md)
                        │
        ┌───────────────┴───────────────────────────────────────────────┐
        │  MEMORY VAULT  memory/ (Obsidian) + graphify-out/graph.json     │
        │  durable knowledge; query the graph, don't dump files          │
        └─────────────────────────────────────────────────────────────┘
```

1. **Portal** (`app/`) — Flask app factory `create_app()` in `app/__init__.py`. Registers
   blueprints, runs `db.create_all()` + `run_migrations()` on every startup, injects sidebar
   stats via a `context_processor`. Owns all durable structured state.
2. **Skill layer** (`.opencode/skills/bb-huge/`) — `SKILL.md` (persona + SOP-0…SOP-6) plus
   lazy-loaded `references/*.md`. Loaded into an agent's context; changes agent *behavior*, not
   the portal. The field-dispatch table (`web`/`mobile`/`binary`/`source_code`) picks which
   methodology/report reference loads.
   `.opencode/` is hand-authored; `scripts/sync_opencode_harness.py` and
   `scripts/sync_opencode_harness.py` produce exact independent provider trees.
   `AGENTS.md` is the opencode/OpenCode root discovery entry point and program
   workspaces link the shared provider trees.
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
Observation (raw signal) ──promote──► Hypothesis (candidate) ──promote──► Finding (DRAFT)
```
Each promoted record back-references its origin, so a Finding traces to its Hypothesis, its
Observation, and any linked EvidenceRecord. **Programs** own Assets; Assets own Endpoints;
ReconEntry rows hang off a Program. A Finding's `field` (`web`/`mobile`/`binary`/`source_code`)
changes which references the skill layer loads. See [04-components.md](04-components.md) for the
full model. Observation `priority` and `rationale` keep triage order explicit.

`app/services/vuln_eval.py` is the single authoritative finding lifecycle core. It derives
facts from immutable profile-specific TestRuns, resolves typed scope/policy,
validates canonical ReportDrafts and evidence-backed severity, records one bounded
adversarial pass, and atomically writes immutable lifecycle events. Web, REST, bulk,
MCP, and compatibility status paths all use that choke point. Platform and bounty
outcomes remain separate from technical lifecycle state. Every decision also carries a
plain-English `triage_decision.reason`/`.next_action`/`.severity_justification`
rendered from the same structured facts — a real triage message, not a code dump.

## Orchestration model (lead + specialists)
The top session is the **lead orchestrator**: it routes work, claims queue items, reviews
specialist output, owns operator questions, and writes the final summary. Specialists (registered
in `.opencode/coordinators.json`) do the focused work and return an evidence-backed handoff:

| Specialist | Owns |
|---|---|
| `recon-agent` | In-scope discovery / attack-surface inventory |
| `identity-manager` | Self-register + maintain authenticated access (the only account-mutating agent) |
| `validator` | Evidence + policy validation of a hypothesis |
| `chain-builder` | Proof-driven chaining of a confirmed primitive |
| `web3-auditor` | In-scope smart-contract analysis |
| `report-writer` | Final triage, safe repro, drafts, lifecycle verdict, submission-ready rewrite |
| `vulnerability-evaluator` | Thin native provider adapter to the shared `vuln-eval-2` core |

Rules that bind this: `.opencode/rules/{orchestration,handoffs,operator-questions,reporting,memory,scriptkid}.md`.
Ownership invariants: one item → one primary owner; helpers can't spawn children, claim work, mutate
lifecycle, or submit; external submission always needs the operator. Full detail in [03-workflows.md](03-workflows.md).

`recon-agent` and every vuln-class hunter agent hold `bb_add_asset`/`bb_add_endpoint`/`bb_add_recon`
(`recon-agent` also holds the batch variants) so newly discovered attack surface — subdomains, live
hosts, endpoints, params, tech fingerprints — survives across sessions/providers in the portal DB
instead of only local `recon/*.txt` files. This does not widen `recon-agent`'s lifecycle boundary:
it still never touches findings or Current Work State.

## Source-of-truth rule (load-bearing)
Structured project facts live in the **portal DB**; reusable knowledge lives in the **memory
vault**; one compact, human-readable `PROGRESS.md` per workspace holds the execution cursor.
`bb-context assemble` combines it with explicitly retrieved relevant sources under a token budget.
There is no transcript archive or parallel checkpoint store. **Nothing important lives only in an
interactive chat** — sessions end and context compacts.

## Runtime & deployment (summary; full in [09](09-deployment.md))
`run.py` → `create_app()` served by **waitress** (prod) or the Flask dev server when
`FLASK_DEBUG=1`. `config.py` reads env. Docker: `docker compose up -d` (**:5500**, hot-reload
mounts, persisted DB + Go-toolkit volumes, `/login` healthcheck). Note the **:5000 vs :5500**
discrepancy between `.env.example` and docker-compose — see [12-troubleshooting.md](12-troubleshooting.md).
