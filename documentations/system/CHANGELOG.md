# CHANGELOG — system documentation & build agents

## 2026-09-11 — Dynamic driving prompt + self-continuation

- Replaced the static `app/worker.py::DEFAULT_PROMPT` with a per-iteration driving prompt assembled
  from live portal state (`app/providers/instructions.py::driving_prompt`): budget/pipeline counts,
  top untested hot/warm Observations (id + rationale, not full bodies), open coverage gaps, answered
  inbox, current short-term goal, and the last blocker — a "live dashboard" message, IDs over prose.
- Added self-continuation: when a hunt session goes idle the worker re-assembles the driving prompt
  from fresh state and re-queries the same resumable session (via a new `next_driving_prompt`
  callback wired through all three providers' `run_hunt`), until a stop condition —
  `hunt_state_is_idle` (no untested hot/warm obs, no ready coverage check, no pending work item),
  budget reached, or the `BB_HUGE_MAX_ITERATIONS` cap (default 12). No manual re-prompting.
- No schema change, no scoring engine; the system-prompt assembly and scope/Stop/Subagent hooks are
  untouched. See documentations/tasks/dynamic-driving-prompt/.

## 2026-09-11 — Resumed upgrade audit and runtime safety enforcement

- Reconciled the autonomous-live checklist after proving the earlier Phase 0–5 completion claim
  was broader than its evidence.
- Made hunt process ownership durable across portal restarts and stop the full provider/MCP process
  group.
- Added the Phase 1 runtime safety hooks: scope plus request/rate ceilings, recursive delegation and
  external-publish denial, destructive HTTP DELETE denial, sanitized request audit events, mandatory
  memory checkpoint on Stop, and specialist handoff enforcement on SubagentStop.
- Restored the specified default `$25` per-hunt budget, added a 100-turn and one-hour ceiling,
  accumulated session/fleet cost correctly, and emitted 50/80/100% cost alerts.
- Moved the live-console artifact locker into the intelligence sidebar to match oh-my-ctf prior art.

## 2026-09-10 — Initial system doc set + system-build agents

Created the top-level system documentation (biggest workflow → smallest primitive, plus how to
upgrade / debug / troubleshoot / evaluate) and the specialist agents that build and run bb-huge
without the operator. Consolidated the earlier `documents/` folder into the repo's `documentations/`
root (house style: numbered files + README router).

### Docs added — `documentations/system/`
- `README.md` — router / map of content, quickstart, doc conventions.
- `01-architecture.md` — whole-system view: portal + MCP bridge + skill layer + memory + goals + harness.
- `02-lifecycles.md` — the 5 lifecycles (onboarding, hunt-unauth, hunt-auth, development, deployment).
- `03-workflows.md` — biggest→smallest: queue loop → dispatch/handoff → specialist SOP → tool call → record.
- `04-components.md` — the 18 models, package ownership, REST surface, the ~77 MCP tools, the priority gap.
- `05-memory.md` — memory architecture + the cognitive-purpose upgrade + mandatory-retention discipline.
- `06-goals-and-prompts.md` — the priority-field fill, the long/short-term goal stack, dynamic prompt assembly.
- `07-sdk-harness.md` — multi-SDK harness, tri-harness sync, the autonomous per-program worker + hooks.
- `08-development-lifecycle.md` — SDLC of bb-huge itself (owned by dev-lifecycle-architect).
- `09-deployment.md` — deployment architecture, config/env/ports, docker, rollback (owned by deployment-architect).
- `10-upgrading.md` — every extension point and the smallest correct way to grow it.
- `11-debugging.md` — logs, request/tool/agent tracing, DB inspection.
- `12-troubleshooting.md` — symptom→cause→fix (ports, PATCH-clobbers-progress, stdout-breaks-MCP, migrations, …).
- `13-evaluation-and-benchmarking.md` — correctness tests + agent-reasoning eval + provider benchmarks + metrics.
- `14-ux-and-interfaces.md` — dual-audience (human + agent) UX for the web app and CLI.
- `CHANGELOG.md` — this file.

### Moved
- `documents/sdk-references/*` → `documentations/sdk-references/*` (one doc root). Path references in
  the lead-orchestrator memory + the prior-art doc updated accordingly.

### Agents added — `.claude/agents/` (system-build, NOT hunting; not in coordinators.json)
- `dev-lifecycle-architect.md` — owns the software lifecycle (design→code→test→docs→memory→commit).
- `deployment-architect.md` — owns deploy/infra/runtime/health/rollback.
- `ux-lead.md` — owns dual-audience design principles, the design system, cross-interface review.
- `ux-web-architect.md` — owns the Flask/Jinja web app UX.
- `ux-cli-architect.md` — owns the `bb.py`/`bb-*.py` CLI UX.

### Notes
- Forward-looking design (the autonomous SDK worker, goal stack, dynamic prompt, priority field,
  cognitive-purpose memory re-cut, tri-harness sync scripts) is marked **[design]** throughout — the
  current system is agent-in-the-loop via Claude Code; these are the roadmap ([../AUTOMATION_ROADMAP.md](../AUTOMATION_ROADMAP.md)).
- Prior art for the autonomous design is `/data/Work/oh-my-ctf` — see `../sdk-references/oh-my-ctf-prior-art.md`.
