---
title: Codex continuous missions stopped with active durable state
status: shipped
provider: codex
reported: 2026-09-13
inbox_id: none
---

# Codex continuous missions stopped with active durable state

## Goal
Make Codex continue explicit long-running bb-huge missions until their durable
state reaches a valid terminal phase.

## Impact
Codex completed one bounded recon pass, checkpointed `status: active` with a
concrete `next_action`, then returned a final answer and waited for another
operator prompt. Low project reasoning defaults and invalid skill identifiers
also weakened routing and analysis compared with the other provider harnesses.

## Reproduction and evidence
1. Exported session `codex-session-01a09c31-d9fb-7890-a747-bddfd55100c4.md`
   begins with “hunting vulnerabilities loop continuous.”
2. The session committed checkpoint `2de104c80b23` with `status: active` and
   “Continue low-rate…” as `next_action`.
3. It immediately returned a final answer saying to resume later. The configured
   Codex Stop hook emitted no JSON and therefore could not request continuation.
4. `scripts/harness_doctor.py --json` reported 21 invalid canonical skills; the
   session first tried the nonexistent path `.codex/skills/recon-osint/SKILL.md`.
5. Global Codex config selected `model_reasoning_effort = "low"` for a complex,
   long-running security workflow.

Expected: native Goal mode owns automatic continuation, the Stop hook catches
an active checkpoint, and valid native skill IDs route without guessed paths.

Actual: continuity recorded the unfinished mission but did not control the turn.

## Proposed change
Use Codex Goal mode for explicit terminal objectives, make the canonical Stop
hook emit Codex JSON and request one continuation for active state, set high
project reasoning for lead and specialists, and repair canonical skill IDs.

## Acceptance checks
- [x] Active Codex Stop output is `decision: block`; terminal/repeated Stop is `{}`.
- [x] Codex orchestration invokes `/goal` or `create_goal` for explicit terminal objectives.
- [x] Project lead and subagents use high reasoning with at most three concurrent specialists.
- [x] Canonical invalid skill count is zero.
- [x] Codex and OpenCode generated harnesses are current.

## Progress
- 2026-09-13: Root cause reproduced from the exported transcript and native rollout.
- 2026-09-13: Canonical hook, orchestration, skill metadata, generator, and regression checks updated.
