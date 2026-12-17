---
title: The Agent Harness & Training Lab
description: How BB-Huge Pro engineers its multi-agent Harness — Referee orchestration, specialist roster, 423 on-demand skills, 3-perspective confirmation poll, tool-driven lanes, and gym/ continuous training.
tags:
  - Guide
  - Harness
  - Multi-Agent
  - Memory
  - Practice Lab
---

# The Agent Harness & Training Lab

A raw model with a giant system prompt is not an agent system. **BB-Huge Pro** separates **model reasoning** from **Harness Engineering** — the structured roles, skills, rules, tool profiles, context assembly, and evaluation loops wrapped around the model.

---

## 1. Referee + Specialist Roster

```mermaid
flowchart TB
    REF["Lead Orchestrator (Referee)<br/>Tracks scope & state · Never probes targets inline"]
    REF -->|"bounded packet"| REC["Recon & JS Hunters<br/>recon-agent · js-recon-hunter"]
    REF -->|"fresh context"| SPEC["16+ Vuln-Class Specialists<br/>access-control · injection · auth · business-logic · web3"]
    REF -->|"read-only advisors"| ADV["Core Advisors<br/>bb-explorer · bb-librarian · bb-oracle · bb-observer · bb-designer"]
    SPEC -->|"leftover clues"| COMB["combinator-hunter<br/>Cross-Host Chain Exploitation"]
    SPEC --> VAL["validator + vulnerability-evaluator<br/>Dual-Session Proof + 3-Perspective Poll"]
    COMB --> VAL
    VAL -->|"confirmed primitive"| FIX["bb-fixer + report-writer<br/>Runnable PoC Script + Platform Draft"]
```

### Why this harness beats a single-agent loop

- **Mandatory delegation:** The lead orchestrator never tests targets directly or anchors on partial results — it collects full batches before deciding the next move.
- **Facts separated from verdicts:** Specialist handoffs isolate raw observed HTTP evidence from conclusion words so one agent's guess never biases another.
- **Role-scoped permissions:** Read-only advisors (`bb-explorer`, `bb-librarian`, `bb-oracle`, `bb-observer`, `bb-designer`) cannot mutate portal state; `bb-fixer` writes and executes runnable `poc_<id>.py` scripts; only `report-writer` owns report drafts.
- **3-perspective confirmation poll:** Before any finding is promoted to `CONFIRMED`, the harness runs three independent lenses (**Attacker · Defender/Triager · Chain**) to filter weak or duplicate claims early.
- **Portal work claims:** Parallel agents claim hosts and vulnerability classes in the portal so two lanes never duplicate effort.

---

## 2. Context Engineering & 423 On-Demand Skills

- **On-demand skill routing (`423` skills):** Instead of dumping massive vulnerability checklists into every prompt, the harness routes only the exact playbook needed for the live tech stack (OAuth, GraphQL, Swagger, SSRF, IDOR, Web3, etc.).
- **Bounded packets (`bb-context assemble`):** Builds token-budgeted packets from `PROGRESS.md`, `bb_get_program_brief`, and relevant Hunt Graph slices so delegated subagents start sharp without inheriting bloated transcripts.
- **Tool-driven lanes (`toolrun.py` + `profiles/*.json`):** Agents execute offensive tools (`httpx`, `nuclei`, `ffuf`, `naabu`, `dalfox`, `sqlmap`, etc.) through JSON profiles that lock safe argv, disable destructive flags, enforce rate/time bounds, and output structured `normalized.jsonl` + `manifest.json` run evidence.

---

## 3. Benchmarking & Continuous Training (`gym/`)

Because hosted models aren't fine-tuned per hunter, **BB-Huge Pro** improves agent performance by measuring and iterating on **the harness and skills** against a local Practice Lab (`gym/`):

```bash
# Run the seeded Practice Lab scorecard (offense 70% / lifecycle 30%)
python3 scripts/bb_gym.py --demo
python3 scripts/bb_gym.py run --scenario hunt --harness

# Continuous training cycle: find weakest competency -> drill -> score delta
python3 scripts/bb_train.py --status
python3 scripts/bb_train.py --run
```

- **Local deliberately-vulnerable range (`gym/range/app.py`):** Machine-graded against `seeded.json` (`8/8` positive-control bugs caught, `0/58` false positives on negative-control trap routes).
- **Measurable harness iteration:** Every skill edit or rule tweak is scored quantitatively (`gym/training-log.jsonl`) before running on real bounty targets.

*Deep engineering docs: [The Referee (Core Idea)](../referee.md) · [Persona Roster](../system/21-opencode-persona-roster.md) · [Tool-Driven Lanes](../system/24-tool-driven-lanes.md) · [Training & Evaluation Gym](../system/18-training-gym.md).*

[Next: 24-Stage Recon & Ranked Leads :material-arrow-right:](recon-and-leads.md){ .md-button .md-button--primary }
