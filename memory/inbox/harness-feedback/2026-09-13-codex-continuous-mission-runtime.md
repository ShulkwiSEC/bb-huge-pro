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
6. The first live acceptance run warned that 325 skill descriptions exceeded
   Codex's catalog budget and used 150,042 input tokens for a trivial prompt.
7. Generated specialist roles referenced 30 nonexistent `.opencode/skills/*`
   paths, while generated ownership prose incorrectly told Codex that `.codex/`
   was the hand-authored source.

Expected: native Goal mode owns automatic continuation, the Stop hook catches
an active checkpoint, and valid native skill IDs route without guessed paths.

Actual: continuity recorded the unfinished mission but did not control the turn.

## Proposed change
Use Codex Goal mode for explicit terminal objectives, make the canonical Stop
hook emit Codex JSON and request up to three bounded continuations for active state, set high
project reasoning for lead and specialists, and repair canonical skill IDs.

## Acceptance checks
- [x] Active Codex Stop output is `decision: block`; terminal/repeated Stop is `{}`.
- [x] Codex orchestration invokes `/goal` or `create_goal` for explicit terminal objectives.
- [x] Project lead and subagents use high reasoning with at most three concurrent specialists.
- [x] Canonical invalid skill count is zero.
- [x] Every canonical specialist skill path exists and generates per-provider paths.
- [x] Generated Codex prose preserves `.claude/` as canonical ownership.
- [x] A live installed-Codex run continued after its initial final answer and committed terminal durable state.
- [x] Codex skill catalog fits budget. Fixed 2026-09-14 by curated materialization: the
  generator writes only ~60 skills into `.codex/skills` (routing base UNION every skill any
  canonical agent/rule names), keeping the full library for Claude/OpenCode. Real `codex exec`
  message downgraded from hard omission ("All descriptions removed and 28 skills not included")
  to soft ("descriptions shortened, Codex can still see every skill"). Project
  `.codex/config.toml` `skills.config` is a proven no-op (global-only), so config-based
  disabling was removed; curation is by what we materialize. `.claude/skills` is not a Codex
  root, so a trimmed skill is unavailable to Codex — a guard keeps every agent-referenced
  skill in the set (test_harness_parity enforces it).
- [x] Codex and OpenCode generated harnesses are current.
- [x] Focused continuity/harness/doctor suite passes all 51 tests.
- [x] Harness doctor reports 325 valid skills, zero duplicates/shadows, and healthy provider generation.

## Progress
- 2026-09-13: Root cause reproduced from the exported transcript and native rollout.
- 2026-09-13: Canonical hook, orchestration, skill metadata, generator, and regression checks updated.
- 2026-09-13: Fixed generated ownership semantics and 30 broken specialist skill paths.
- 2026-09-13: Attempted to curate the Codex discovery catalog via project `skills.config`; proven a no-op and removed.
- 2026-09-14: Curated the Codex catalog by MATERIALIZATION instead — generator writes only ~60 skills (routing base ∪ agent/rule-referenced) into `.codex/skills`. Budget message downgraded to the soft "every skill still visible" state; 41/41 focused tests pass; doctor green.
- 2026-09-13: Native acceptance passed; transcript and summary stored under `artifacts/harness-eval/20260913T223500Z-codex-stop-live/`.
- 2026-09-13: Final regression passed 51/51 focused checks and 108/109 repository-wide checks; the sole unrelated failure is a pre-existing Discord notification copy mismatch.
- 2026-09-16: Stop-hook continuation was removed after a saved hunt proved it could replay stale state indefinitely. Native Goal mode remains the continuation owner; see `2026-09-16-stop-hook-stale-continuation-loop.md`.
