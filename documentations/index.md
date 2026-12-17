---
title: Home
description: BB-Huge Pro — a self-hosted bug bounty workbench for hunters and AI security engineers, combining a typed Knowledge Graph with exploit-chain inference, a multi-agent Harness, 24-stage recon, and a Practice Lab.
hide:
  - navigation
  - toc
tags:
  - Overview
  - Guide
---

# BB-Huge Pro — AI-Assisted Bug Bounty Workbench

**BB-Huge Pro** is the advanced, self-hosted bug bounty workbench built for hunters and AI security engineers. It combines a **typed Knowledge Graph (v9)** that infers cross-host exploit chains, a **multi-agent Harness** with 423 on-demand security skills, a **24-stage checkpointed recon engine**, a local **web portal** with **121 MCP tools**, and a **Practice Lab** for benchmarking agents — a completely different level from the public [bb-huge](https://github.com/ShulkwiSEC/bb-huge/) release.

[See Real Hunt Cases :material-bug-check:](guide/case-studies.md){ .md-button .md-button--primary }
[Knowledge Graph Deep Dive :material-graph-outline:](guide/knowledge-graph.md){ .md-button }
[Open Slides :material-presentation-play:](slides/){ .md-button }

![70-minute BB-Huge Pro hunting cadence: automated recon, JS subagent, API analyzer, specialist swarm, dual-session verification, confirmed PoC](assets/bb-huge-cadence.gif)

---

## Core architecture at a glance

<div class="grid cards" markdown>

-   :material-bug-check:{ .lg .middle } **Real Hunt Cases & Proof**

    ---

    Cross-host Account Takeover chains derived by graph inference, real business-logic cookie flips, and confirmed SQLi / OAuth / unauth file write findings tracked in the portal.

    [:octicons-arrow-right-24: Read Case Studies](guide/case-studies.md)

-   :material-graph-outline:{ .lg .middle } **Typed Knowledge Graph & Chain Inference**

    ---

    52 directional predicates, banned vague wiki links, bi-temporal validity, automatic `ENABLES_CROSS_HOST_CHAIN` → `COMPLETES_ATTACK_CHAIN` rules, and a 3-layer FalkorDB GraphRAG stack.

    [:octicons-arrow-right-24: Explore Knowledge Graph](guide/knowledge-graph.md)

-   :material-account-group:{ .lg .middle } **The Agent Harness & Specialists**

    ---

    Lead Referee that never hunts inline, 16+ vuln-class specialists, `combinator-hunter` for chains, 423 skills loaded on demand, 3-perspective confirmation poll, and `bb_gym.py` continuous training.

    [:octicons-arrow-right-24: Explore The Harness](guide/agents-and-memory.md)

-   :material-radar:{ .lg .middle } **24-Stage Recon & Ranked Leads**

    ---

    Zero-AI-token attack surface discovery across 6 phases, atomic SHA-256 checkpoints, content-proof detection (`0/58` false alarms), and priority-scored leads with next steps.

    [:octicons-arrow-right-24: Recon & Leads](guide/recon-and-leads.md)

-   :material-monitor-dashboard:{ .lg .middle } **Interactive Web Portal (7 Views)**

    ---

    Dashboard, Programs, Target Surface, interactive Sigma.js Hunt Graph, Intelligence ladder, Findings registry, and Operator Inbox with click-to-zoom walkthrough.

    [:octicons-arrow-right-24: Web App Tour](guide/web-app.md)

-   :material-shield-check:{ .lg .middle } **Identities, Reports & Guardrails**

    ---

    Dual-session test accounts, pre-submission evaluation across 6 bounty platforms, local Practice Lab (`gym/`), plus code-enforced policy & scope guardrails (`tool_policy.py`).

    [:octicons-arrow-right-24: Accounts & Reports](guide/reports.md) · [:octicons-arrow-right-24: Live Policy Gate](guide/rules-and-scope.md)

</div>

---

## Quick start (via Claude)

Paste this prompt into a fresh **Claude Code** session — Claude clones **BB-Huge Pro**, walks you through `./setup.sh` (deps, CLI, `.env`/`DEV_KEY`, optional platform keys & FalkorDB), verifies diagnostics, starts the portal, and initializes your first program:

```text
Set up BB-Huge Pro end-to-end on this machine:
1. Clone https://github.com/ShulkwiSEC/bb-huge-pro.git and cd bb-huge-pro.
2. Run ./setup.sh interactively — install Python & harness deps, link bb-huge CLI, create .env + DEV_KEY, ask which optional platform API keys I want to configure, and run doctor.
3. Ask whether to install the FalkorDB Knowledge Graph stack and print my Browser URL + credentials if enabled.
4. Start the local portal (`python run.py`) and help me initialize my first scoped program with `/bb-huge init`.
```

- **[Full Install via Claude Prompt](guide/setup.md)** · **[All 121 Portal MCP Tools](reference/mcp-tools.md)** · **[All 24 Recon Stages](reference/recon-stages.md)** · **[Topic Explorer & Tags](tags.md)**
