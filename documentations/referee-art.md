---
title: "Referee Art"
tags:
  - Harness
  - Multi-Agent
  - Architecture
---

```
          ┌───────────────── ORCHESTRATOR (Just a referee) ────────────────────────┐
          │dispatches one contract at a time · reads every report before judging   │
          └──────────────┬──────────────────────────────────────────────────┬──────┘
                 dispatch│                                      reports back│
                         ▼                                                  ▲
 RECON ──▶ GAP CHECK ──▶ HUNT ──▶ CHAIN-SYNTHESIS ──▶ VALIDATE ──▶ IMPACT ──▶ WRITE
 (recon-agent)             (specialty          (combinator-     (validator   (vuln-   (report-
                             roster)             hunter)          +evaluator) evaluator) writer)
             │                        ▲
             ▼                        │
      DEFINE-SPECIALTY ─────── "not interesting alone" facts pile up here
      (gated roster growth)
```
