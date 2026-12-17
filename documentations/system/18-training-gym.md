---
title: "Training & evaluation gym"
tags:
  - Practice Lab
  - Evaluation
  - Harness
---

# Training & evaluation gym

The gym trains and scores the three provider harnesses (opencode, opencode, OpenCode)
on the bug-bounty lifecycle. Because the models are hosted (no fine-tuning),
"training" is two levers: the **curriculum + skills** the agents load, and a
**headless eval loop** that scores each provider and surfaces gaps to iterate on.

## Where things live (code, not docs)

The gym is a runnable subsystem, so it sits at the repo top level beside `app/`
and `scripts/` — not under `documentations/`. This file is the overview; the full
operator guide lives next to the code.

| Path | What it is |
|------|-----------|
| `scripts/bb_gym.py` | Headless runner + scorer (`run-all`, `run`, `--demo`) |
| `gym/range/app.py` | Featherweight deliberately-vulnerable practice app (Flask, localhost); `--check` → `RANGE_OK` |
| `gym/range/seeded.json` | Machine answer key the scorer reads (per-bug `detect_signals`, CVSS; trap `claim_signals`) |
| `gym/range/SEEDED.md` | Human answer key (do not serve to a hunter) |
| `gym/scenarios/*.json` | 1 live black-box hunt + 3 offline fixtures (report / self-eval / CVSS) |
| `gym/results/<ts>/` | Per-run transcripts + scorecard (git-ignored) |
| `gym/README.md` | **Full operator guide** — quickstart, scoring model, drilling exploitation depth, extending, cost/safety |
| `scripts/bb_train.py` | Continuous-learning driver: pick weak spot → download a new non-duplicate challenge → run headless → score delta → ledger + dated report (`--status`, `--run`) |
| `TRAIN.md` | Copy-paste agentic runbook — paste into any provider to run one full training cycle (download → run → distill → re-measure → report) |
| `gym/reports/`, `gym/training-log.jsonl` | Durable training history (tracked) |
| `.opencode/skills/bb-huge/references/bb-lifecycle-curriculum.md` | The weighted competency map (offense 70 / lifecycle 30) |
| `.opencode/skills/bb-huge/references/post-exploitation.md` | Impact-proof methodology (the 70% offense focus) |

## Quick use

```bash
python3 scripts/bb_gym.py --demo        # network-free scorer self-check
python3 scripts/bb_gym.py run-all       # all 3 providers → readiness scorecard
python3 scripts/bb_gym.py run --provider opencode --scenario hunt --harness
```

Ready bar: total ≥ 60 **and** offense ≥ 42 (out of 100). Scoring is signal/rubric
based — a fast readiness probe, not a human grader.

## Iteration loop

```
measure (run-all) → read scorecard/transcripts → find weakest competency
  → harden the skill/curriculum (train) and/or sharpen the scorer (measure)
  → sync_harness.py → measure again
```

## Continuous training (hands-off daily cycle)

`scripts/bb_train.py --run` automates one cycle: find the weakest competency from
the last scorecard, download a **new, non-duplicate** challenge that targets it
(deduped against `memory/kb/manifest.json` + the ledger), run the gym headless,
score the delta, append `gym/training-log.jsonl`, and write
`gym/reports/training-<date>.md`. `--status` previews the weak spot + next challenge
without running. To drive the full cycle *including* the distillation step (turning
the downloaded knowledge into stronger skills), paste `TRAIN.md` into any provider
session.

See `gym/README.md` §3 for the step-by-step recipe to drill exploitation depth
(the known weak spot), §5 to add scenarios/bugs, a with-harness eval mode, or an
LLM-judge pass, and §6 for the safety boundary (the gym proves readiness on an
authorized practice target; it does not authorize hunting real apps).
