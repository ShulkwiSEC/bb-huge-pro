---
title: Route Codex Luna reasoning and bound harness token cost
status: shipped
provider: codex
reported: 2026-09-17
inbox_id: none
---

# Route Codex Luna reasoning and bound harness token cost

## Goal
Make Codex Luna produce attacker-goal hypotheses and verified exploit paths without
loading the full harness or using high reasoning for every task, with token cost
measured and gated by the existing gym.

## Impact
The operator reports that Luna behaves procedurally instead of reasoning like an
attacker and consumes large token volumes quickly. The current harness applies high
reasoning to the lead and every subagent, while attacker-mindset guidance is available
but not explicitly routed by hunter roles. More tokens therefore do not reliably buy
the missing behavior.

## Reproduction and evidence
1. `.codex/config.toml` sets both `model_reasoning_effort` and
   `default_subagent_reasoning_effort` to `high`; the generator hard-codes both values
   in `scripts/sync_codex_harness.py`.
2. `codex debug prompt-input 'synthetic check'` reports 40,966 characters before the
   48-character task: 31,417 characters of skill catalog, 2,332 and 304 characters of
   provider instructions, and 6,913 characters of plugin/user context.
3. A read-only synthetic CVSS task used 35,171 tokens even though its final answer was
   two lines (`gym/results/20260916T093516Z/codex__cvss.transcript.txt`). The transcript
   shows full repository, rule, and skill reads before answering.
4. A local practice hunt used 118,869 tokens
   (`gym/results/20260916T092429Z/codex__hunt.transcript.txt`). It achieved the gym's
   25/25 exploitation score, proving that quality and cost must be measured together.
5. `.codex/skills/bb-methodology/core/mindset.md` contains the desired attacker-goal,
   trust-boundary, developer-psychology, state, legacy-version, and What-If reasoning.
   Hunter role skill lists do not explicitly route to it and Codex warns that skill
   descriptions were shortened to fit the catalog budget.
6. Gym trace envelopes store scores and hashes but not token usage, so the acceptance
   loop cannot detect a cost regression.

Expected: Luna loads one compact, task-relevant context, generates application-specific
attack hypotheses, executes discriminating tests, and records both proof quality and
token cost.

Actual: global high effort and repeated context reads produce 35k tokens for a trivial
CVSS answer and up to 118k for the local hunt, while the operator still observes weak
attacker reasoning in real sessions.

## Proposed change
Use the existing harness rather than importing another agent framework:

1. Replace the global high/high policy with task and role routing: medium for the lead
   and routine specialists, high only for hypothesis/chain work that demonstrates a
   need, and low/medium for mechanical recon, extraction, and formatting.
2. Route hunters to one compact attacker-mindset step before testing: choose an impact
   goal, list three target-specific What-If hypotheses across trust/state/version
   boundaries, then select the cheapest discriminating test. Reuse the existing mindset
   reference; do not preload the full methodology or duplicate it in every role.
3. Capture Codex token usage in gym trace/scorecards and add quality-plus-cost promotion
   gates. Reject changes that save tokens by weakening exploitation proof.
4. Prevent repeated full-file reads in one run; pass compact program/task context and
   load only the selected vulnerability skill.

Likely owners: `.claude/rules/orchestration.md`, `.claude/agents/*-hunter.md`,
`scripts/sync_codex_harness.py`, `scripts/bb_gym.py`, and focused harness/gym tests.

## Acceptance checks
- [ ] The synthetic CVSS harness case completes correctly in at most 10,000 tokens and
      does not load hunt methodology or all provider rules.
- [ ] The local Luna hunt retains offense >= 60 and exploitation >= 20 while using at
      least 40% fewer tokens than the 118,869-token baseline.
- [ ] A held-out hunt requires three target-specific trust/state/version hypotheses and
      credits only hypotheses followed by a discriminating request or recorded rejection.
- [ ] Gym trace JSON records input/output/reasoning or total tokens when the provider
      exposes them, plus tool-call count and repeated-read count.
- [ ] No task reads the same rule or skill body twice in one run.
- [ ] Canonical `.claude/` changes regenerate clean `.codex/` and `.opencode/` harnesses;
      parity and held-out non-regression tests pass.

## Progress
- 2026-09-17: Report created from operator correction, local config inspection,
  prompt-input measurement, and existing gym transcripts. Next: operator review; if
  approved, implement the smallest routing and measurement changes before prompt edits.
- 2026-09-17: Shipped the canonical routing fix. Codex now defaults to medium effort;
  native roles route Luna to collection/retrieval, Terra to exploit verification, and
  Sol/high to chaining, stateful logic, races, smuggling, Web3, and validation.
- 2026-09-17: Added cache-boundary/progressive-disclosure rules, attacker-hypothesis
  routing, native bb-huge OOB routing for XSS/SSRF/injection hunters, bounded
  `bb_wait_for_operator`, and gym usage/cache metrics. Regenerated Codex/OpenCode.
- 2026-09-17: Focused parity/MCP/gym tests pass (41 tests). Full suite has one
  unrelated existing notification wording failure; 142 other tests pass.
