# bb-huge System Documentation

The whole system, biggest workflow to smallest primitive: **how everything works, how to
upgrade it, how to debug and troubleshoot it, and how to evaluate and benchmark it.** This is
the top-level companion to the per-subsystem sets (e.g. [identity-subsystem](../identity-subsystem/README.md))
and the SDK research in [sdk-references](../sdk-references/README.md).

> Written 2026-09-10. bb-huge is being taken from "a portal an agent talks to" toward a
> **fully autonomous, multi-SDK bug-bounty hunter** (see [AUTOMATION_ROADMAP.md](../AUTOMATION_ROADMAP.md)).
> These docs describe the current system honestly and mark forward-looking design as **[design]**.

## The one-paragraph model

bb-huge is three things over MCP: a **Portal** (Flask + SQLite: findings, programs, recon,
the Observation→Hypothesis→Finding signal pipeline, assets/endpoints, identities, inbox), a
**skill layer** (`.claude/skills/bb-huge/` — the persona/SOPs that turn any agent into a
disciplined hunter), and **`mcp_server.py`**, the stdio bridge translating ~90 MCP tool calls
into the portal's REST API. Around that sits an **orchestration model** (a lead session that
routes work to specialist agents) and a **memory vault** (Obsidian/Graphify). The autonomous
layer drives all of it with an SDK agent loop, per-program **goals**, and a per-hunt
**dynamically-assembled system prompt**.

## Read in this order (biggest → smallest)

| # | Doc | Altitude | For |
|---|---|---|---|
| — | [01-architecture.md](01-architecture.md) | whole system | How every part fits: portal, MCP bridge, skill layer, memory, goals, harness |
| — | [02-lifecycles.md](02-lifecycles.md) | lifecycles | The 5 lifecycles: onboarding, hunt (unauth), hunt (auth), **development**, **deployment** |
| — | [03-workflows.md](03-workflows.md) | workflows | Biggest→smallest: lead queue loop → dispatch → specialist SOP → tool call → one record |
| — | [04-components.md](04-components.md) | primitives | Data model, packages, REST API surface, the ~90 MCP tools |
| — | [05-memory.md](05-memory.md) | cross-cutting | Memory architecture + the cognitive-purpose upgrade; grow/rebuild/query |
| — | [06-goals-and-prompts.md](06-goals-and-prompts.md) | cross-cutting | The long/short-term goal stack + dynamic system-prompt assembly |
| — | [07-sdk-harness.md](07-sdk-harness.md) | cross-cutting | Multi-SDK harness (Claude/Codex/OpenCode), tri-harness sync, the autonomous worker |
| — | [08-development-lifecycle.md](08-development-lifecycle.md) | build | SDLC of bb-huge itself — owned by `dev-lifecycle-architect` |
| — | [09-deployment.md](09-deployment.md) | ship | Deployment architecture — owned by `deployment-architect` |
| — | [10-upgrading.md](10-upgrading.md) | build | Extension points across the whole system |
| — | [11-debugging.md](11-debugging.md) | operate | Where the logs are, how to trace a request/tool/agent |
| — | [12-troubleshooting.md](12-troubleshooting.md) | operate | Symptom → cause → fix (the known gotchas) |
| — | [13-evaluation-and-benchmarking.md](13-evaluation-and-benchmarking.md) | measure | Tests, the eval harness, provider benchmarks, metrics |
| — | [14-ux-and-interfaces.md](14-ux-and-interfaces.md) | build | Dual-audience (human + agent) UX for the web app and CLI — owned by the UX team |
| — | [CHANGELOG.md](CHANGELOG.md) | — | Exact inventory of what this doc set + the new agents added |

## The specialist agents that maintain this system (work without the operator)

These live in `.claude/agents/` and are **not** hunting specialists — they build and run bb-huge.

| Agent | Owns | Follows |
|---|---|---|
| `dev-lifecycle-architect` | Software lifecycle: design→code→test→docs→memory→commit | [08](08-development-lifecycle.md), [01](01-architecture.md), [10](10-upgrading.md) |
| `deployment-architect` | Deploy/infra/runtime/rollback/observability | [09](09-deployment.md), [11](11-debugging.md) |
| `ux-lead` | Dual-audience design principles, design system, cross-interface review | [14](14-ux-and-interfaces.md) |
| `ux-web-architect` | The Flask/Jinja web app UX (human operator + agent-readable) | [14](14-ux-and-interfaces.md) |
| `ux-cli-architect` | The `bb.py` / `omc`-style CLI UX (human + stable JSON for agents) | [14](14-ux-and-interfaces.md) |

## 60-second orientation

```bash
cp .env.example .env            # set SECRET_KEY + DEV_KEY (see 12-troubleshooting: port is :5500 in docker)
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python run.py                   # waitress in prod, Flask dev server if FLASK_DEBUG=1
# or: docker compose up -d      # :5500
python -m unittest tests/test_api.py -v
```

## Conventions for these docs
- One concern per file, numbered by reading order; `README.md` is the router.
- Ground every claim in a real file/line or a runnable command. Mark unbuilt design **[design]**.
- Update [CHANGELOG.md](CHANGELOG.md) when a file is added/changed.
- The portal DB and per-program continuity files are the source of truth — not chat, not these docs.
