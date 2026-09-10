# Goal — bb-huge autonomous, live, end-to-end

**Ship bb-huge as a fully autonomous bug-bounty hunter that runs a real program end to end — from
installing a program, through recon → prioritize → hypothesize → test → validate → chain → report,
to an operator-gated submit or a local save — with a smart live web console (and CLI console) that
matches the oh-my-ctf console feature-for-feature and goes beyond it.**

Not a demo, not synthetic. When this goal is done, an operator can add a real program, press Start,
watch the agent work live in the console, answer its questions in the Inbox, and end with a
submission-ready report either published on the platform (with their approval) or saved locally.

## Who executes this
A coding agent (Claude Code or Codex) reads this folder and implements it. Start at
[README.md](README.md) for how to work the folder, then [long-term-goal.md](long-term-goal.md) for
the outcome + completion gates, then advance [short-term-goals.md](short-term-goals.md) one item at
a time.

## What "the idea we were working on" is (context)
The full design already exists in `documentations/system/` (architecture, lifecycles, workflows,
memory, goals/prompts, SDK harness, deployment, UX) and `documentations/sdk-references/` (Claude/
Codex/OpenCode + the `oh-my-ctf` prior art at `/data/Work/oh-my-ctf`). This folder is the **build
order + acceptance gates** that turn that design into shipped, live software. It does not re-explain
the design; it references it.

## The five things this upgrade delivers
1. **The autonomy brain** — per-program goal stack, dynamic system-prompt assembly, and the missing
   `priority` signal on Observations. (`documentations/system/06-goals-and-prompts.md`)
2. **The autonomous worker** — one resumable SDK session per program driving the MCP portal, with
   scope/memory/handoff hooks and start/stop/resume/interrupt + budget ceilings.
   (`documentations/system/07-sdk-harness.md`)
3. **Durable execution** — agent-session + runtime-event tables, ordered replayable activity,
   idempotent recovery, cost/token accounting. (`AUTOMATION_ROADMAP.md` §2)
4. **The live console (web + CLI)** — the operator's cockpit. Full oh-my-ctf parity **plus**
   bug-bounty-native features. This is the headline surface. See [console-spec.md](console-spec.md).
5. **Report → submit/save** — draft snapshot, platform-specific rewrite (HackerOne / bugbounty.sa),
   operator-gated publish, or local save. (`documentations/system/03-workflows.md` L4, reporting rule)

## Hard constraints (never violated)
- **Scope guard:** only test assets in the active program's `scope.yaml`. A scope violation is a
  build failure, not a warning.
- **Operator-gated external actions:** external submission and follow-up always require operator
  approval; `bbsa reports push` stays disabled unless `BBSA_ALLOW_PUSH=1` + `--agree`, never
  persisted. Permission to hunt is never permission to submit.
- **Source of truth:** portal DB + per-program continuity, never chat/transcript.
- **Ponytail:** smallest change that works; reuse before adding; no speculative dependencies; add
  Redis/Celery/Postgres/WebSocket scaling only when a measured limit forces it.
- **Dual-audience:** every console/CLI surface serves a human and an agent at once
  (`documentations/system/14-ux-and-interfaces.md`).

## On the outcome (honest, stated once)
This plan builds the **capability, safety rails, and measurement** that maximize the odds of finding
high-severity bugs and make yield **observable** (the eval matrix + portal metrics: signal→finding
conversion, cost per finding). The specific rate ("criticals per week") depends on which programs and
targets are in scope, their maturity, and disclosure timing — it is reported as a **measured metric**,
never asserted as a software guarantee. This keeps claims honest without lowering the engineering bar.

## Definition of done (top line)
The system runs a real program end to end, live, with the console at full parity+extras, all
completion gates in [long-term-goal.md](long-term-goal.md) proven, and the final checklist in
[definition-of-done.md](definition-of-done.md) fully checked. Read those two for the exact bar.
