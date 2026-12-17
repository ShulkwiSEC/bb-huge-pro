---
title: "Harness engineering research → bb-huge decisions"
tags:
  - Harness
  - Practice Lab
  - Architecture
---

# Harness engineering research → bb-huge decisions

This is the evidence-backed synthesis of the harness, opencode-pattern, and
self-improvement resources collected on 2026-09-16. It is a design input, not a
claim that every vendor or paper result is independently audited.

## Common model

Across the sources, a harness is the non-model system: loop engine, context and
compaction, skills/tools/MCP, orchestration, persistence, hooks, permissions,
sandbox, and evaluation. The useful unit is a repeatable behavior with a
verifier, not a longer prompt.

The strongest recurring loop is:

```text
run → trace → verifier-grounded failure signature → bounded candidate
    → held-in improvement + held-out non-regression → accept/reject → next run
```

## What maps cleanly to bb-huge

| Research pattern | Existing bb-huge surface | Decision |
|---|---|---|
| Map, not encyclopedia; progressive disclosure | `AGENTS.md`, `.opencode/rules/`, focused skills/references, Graphify | Keep the map; do not grow `AGENTS.md` into a manual. |
| Durable knowledge and resumable work | Portal, `memory/`, one `PROGRESS.md`, bounded context assembly | Keep sources separate; retrieve only decision-relevant records. |
| Planner / maker / checker separation | lifecycle phases, specialist roles, validator/report-writer, provider acceptance tests | Keep; checker must be independent where practical. |
| Deterministic middleware and permissions | provider write guards, MCP/API authorization | Keep enforcement outside the self-edit loop. |
| Progressive skill/tool loading | curated opencode catalog, lazy references, link-repair generator | Keep; automatic link repair prevents silent capability loss. |
| Observability as source of truth | gym scorecards/transcripts, portal records, Current Work State | Keep the cursor human-readable; detailed evidence stays in Portal. |
| Candidate lineage and conservative promotion | self-harness prompt and self-improve log | Add held-in/held-out acceptance and protected evaluator/runner/model. |
| Parallel independent work | Portal claims and native agent threads | Use only for independent work; workers return focused results for lead review. |
| HITL approval and circuit breakers | approval gates, stop/continuation limits, scope/submit gates | Preserve for live bounty actions; unattended loops remain bounded. |

## Implemented from this review

- `.opencode/prompts/self-harness-development.md` now requires a verifier-grounded
  failure signature, a declared editable surface, predicted regressions, and
  held-in/held-out acceptance with the evaluator and runner frozen.
- `scripts/repair_skill_links.py` repairs dead canonical skill references in one
  reusable pass; generators preserve curated catalog size while materializing
  valid linked skills for independent providers.
- `scripts/bb_gym.py --harness` evaluates from the real project harness while
  keeping the synthetic target localhost-only and the prompt read-only.
- Gym exploitation scoring now uses explicit impact signals and strips the echoed
  input prompt before scoring, so scores measure observed behavior rather than
  answer-key leakage.
- Gym runs now emit `run.json` and one trace envelope per provider/scenario with
  evaluator and harness digests, score details, and a transcript hash; metadata
  contains no transcript or credential content.

## Remaining bounded candidates

1. Add a small held-out gym scenario split and promotion report for self-harness
   candidates.
2. Add a compact tool-success/error summary to doctor and scorecards; do not add
   a telemetry dependency until local traces demonstrate the need.

## Sources reviewed

- [Lilian Weng — Harness Engineering for Self-Improvement](https://lilianweng.github.io/posts/2026-07-04-harness/)
- [OpenAI — Harness engineering](https://openai.com/index/harness-engineering/)
- [LangChain — The Anatomy of an Agent Harness](https://www.langchain.com/blog/the-anatomy-of-an-agent-harness)
- [Arize — Closing the Loop](https://arize.com/blog/closing-the-loop-coding-agents-telemetry-and-the-path-to-self-improving-software/)
- [Self-Harness (arXiv:2606.09498)](https://arxiv.org/html/2606.09498v1)
- [Harness-of-Harness (arXiv:2609.01481)](https://www.alphaxiv.org/abs/2609.01481)
- [David Daniel — Harness Engineering](https://daviddaniel.tech/research/papers/harness-engineering/)
- [From Prompts to Loops](https://medium.com/@KilgortTrout/from-prompts-to-loops-a-practical-guide-to-building-agentic-workflows-in-opencode-and-opencode-0b57234452ed)
- [opencode Engineering Playbook](https://github.com/JordiCorbilla/opencode-engineering-playbook)
- [opencode Agentic Patterns](https://artvandelay.github.io/opencode-agentic-patterns/), including [prompt chaining](https://artvandelay.github.io/opencode-agentic-patterns/learning-material/01-prompt-chaining/), [parallelization](https://artvandelay.github.io/opencode-agentic-patterns/learning-material/03-parallelization/), [reflection](https://artvandelay.github.io/opencode-agentic-patterns/learning-material/07-reflection/), [memory](https://artvandelay.github.io/opencode-agentic-patterns/learning-material/08-memory-management/), [HITL](https://artvandelay.github.io/opencode-agentic-patterns/learning-material/13-human-in-the-loop/), [retrieval](https://artvandelay.github.io/opencode-agentic-patterns/learning-material/14-knowledge-retrieval/), [reasoning](https://artvandelay.github.io/opencode-agentic-patterns/learning-material/15-reasoning/), [inter-agent communication](https://artvandelay.github.io/opencode-agentic-patterns/learning-material/19-inter-agent-communication/), [evaluation and monitoring](https://artvandelay.github.io/opencode-agentic-patterns/learning-material/20-evaluation-monitoring/), and the [complete example](https://artvandelay.github.io/opencode-agentic-patterns/learning-material/complete-agent-example/).
- [opencode Agentic Patterns source repository](https://github.com/artvandelay/opencode-agentic-patterns)
