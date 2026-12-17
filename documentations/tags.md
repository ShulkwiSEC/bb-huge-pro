---
title: Topic Explorer & Tags
description: Browse every BB-Huge Pro guide, live auto-synced reference, and deep engineering spec by topic or tag.
---

# Topic Explorer & Tags

Jump straight to a topic below, or browse the complete tag index underneath.

<div class="grid cards" markdown>

-   :material-bug-check:{ .lg .middle } **Real Hunt Cases & Proof**

    ---

    Cross-host Account Takeover chains, business-logic cookie flips, confirmed findings breakdown, and the 70-minute hunt cadence.

    [:octicons-arrow-right-24: Case Studies](guide/case-studies.md) · [:octicons-arrow-right-24: Why BB-Huge Pro](guide/why.md)

-   :material-graph-outline:{ .lg .middle } **Knowledge Graph & GraphRAG**

    ---

    52 directional predicates, automatic `graph_infer.py` exploit chains, 3-layer FalkorDB architecture, and runnable Cypher queries.

    [:octicons-arrow-right-24: Knowledge Graph](guide/knowledge-graph.md) · [:octicons-arrow-right-24: GraphRAG Builder](system/graphrag-builder.md)

-   :material-account-group:{ .lg .middle } **The Agent Harness & Practice Lab**

    ---

    Lead Referee orchestrator, 16+ vuln-class specialists, 423 on-demand skills, `combinator-hunter`, and `bb_gym.py` continuous training.

    [:octicons-arrow-right-24: The Harness](guide/agents-and-memory.md) · [:octicons-arrow-right-24: The Referee](referee.md)

-   :material-radar:{ .lg .middle } **Recon, Portal & Guardrails**

    ---

    24 checkpointed recon stages, 7-screen interactive Web App Tour, live Policy Gate Simulator, and `ScopeGuard`.

    [:octicons-arrow-right-24: Recon & Leads](guide/recon-and-leads.md) · [:octicons-arrow-right-24: Web App Tour](guide/web-app.md) · [:octicons-arrow-right-24: Policy Gate](guide/rules-and-scope.md)

-   :material-rocket-launch:{ .lg .middle } **Setup, Daily Loop & Reports**

    ---

    Quick start via Claude Code, daily hunt loop, dual-session Identity Subsystem, and pre-submission evaluation for 6 bounty platforms.

    [:octicons-arrow-right-24: Setup](guide/setup.md) · [:octicons-arrow-right-24: Daily Hunt](guide/daily-hunt.md) · [:octicons-arrow-right-24: Reports](guide/reports.md)

-   :material-api:{ .lg .middle } **Live Auto-Synced Reference**

    ---

    121 searchable MCP tools, 24 live recon stages, CLI commands, and full REST API reference.

    [:octicons-arrow-right-24: 121 MCP Tools](reference/mcp-tools.md) · [:octicons-arrow-right-24: 24 Recon Stages](reference/recon-stages.md) · [:octicons-arrow-right-24: CLI](bb-cli-manual.md)

</div>

---

## All tags

### :material-tag-outline: Architecture (16)

- [01 — Architecture: how everything works](system/01-architecture.md)
- [02 — Lifecycles (the biggest workflows)](system/02-lifecycles.md)
- [04 — Components: the smallest units](system/04-components.md)
- [05 — Memory architecture (and how to upgrade it)](system/05-memory.md)
- [08 — Development lifecycle (building bb-huge itself)](system/08-development-lifecycle.md)
- [14 — UX & interfaces (human + agent, both at once)](system/14-ux-and-interfaces.md)
- [20 — Recon engine (deterministic, resumable pipeline)](system/20-recon-engine.md)
- [Agent orchestration](agent-orchestration/README.md)
- [Architecture](identity-subsystem/01-architecture.md)
- [Architecture](vulnerability-evaluation/01-architecture.md)
- [bb-huge system documentation](system/README.md)
- [Delivery plan](vulnerability-evaluation/04-delivery-plan.md)
- [Harness engineering research → bb-huge decisions](system/19-harness-research.md)
- [Identity Subsystem — Documentation](identity-subsystem/README.md)
- [Referee Art](referee-art.md)
- [The core idea: an orchestrator that never hunts](referee.md)

### :material-tag-outline: Case Studies (1)

- [Real Hunt Cases & Results](guide/case-studies.md)

### :material-tag-outline: CLI (2)

- [bb CLI manual (for humans)](bb-cli-manual.md)
- [Daily Hunt Playbook](hunter-guide.md)

### :material-tag-outline: Evaluation (9)

- [Architecture](vulnerability-evaluation/01-architecture.md)
- [Delivery plan](vulnerability-evaluation/04-delivery-plan.md)
- [Evaluation & Verification](identity-subsystem/09-evaluation.md)
- [Evaluation contract](vulnerability-evaluation/02-evaluation-contract.md)
- [Neutral OpenCode context acceptance](system/25-neutral-context-benchmark.md)
- [Pre-submission vulnerability evaluation](vulnerability-evaluation/README.md)
- [Test Accounts & Reports](guide/reports.md)
- [Training & evaluation gym](system/18-training-gym.md)
- [UX and interfaces](vulnerability-evaluation/03-ux-and-interfaces.md)

### :material-tag-outline: GraphRAG (4)

- [23 — Semantic knowledge layers (raw → entities → map)](system/23-semantic-knowledge-layers.md)
- [24 — Unified knowledge ecosystem (architecture and runbook)](system/24-unified-knowledge-ecosystem.md)
- [GraphRAG Builder](system/graphrag-builder.md)
- [Knowledge Graph & Chain Inference](guide/knowledge-graph.md)

### :material-tag-outline: Guide (11)

- [Automated Recon & Leads](guide/recon-and-leads.md)
- [Daily Hunt Loop](guide/daily-hunt.md)
- [Home](index.md)
- [Install & Setup](guide/setup.md)
- [Knowledge Graph & Chain Inference](guide/knowledge-graph.md)
- [Policy Gate & Scope Guardrail](guide/rules-and-scope.md)
- [Real Hunt Cases & Results](guide/case-studies.md)
- [Test Accounts & Reports](guide/reports.md)
- [The Agent Harness & Training Lab](guide/agents-and-memory.md)
- [Web App Tour](guide/web-app.md)
- [Why BB-Huge Pro](guide/why.md)

### :material-tag-outline: Harness (14)

- [23 — Roster, brief tooling, and new hunting agents (2026-11-03)](system/23-roster-and-brief-tooling.md)
- [24 — Tool-driven lanes: policy-gated offensive tooling](system/24-tool-driven-lanes.md)
- [Agent orchestration](agent-orchestration/README.md)
- [Agent, Orchestration & Context Wiring](identity-subsystem/05-agent-and-orchestration.md)
- [Current Work State and context assembly](agent-continuity/README.md)
- [Daily Hunt Loop](guide/daily-hunt.md)
- [Harness engineering research → bb-huge decisions](system/19-harness-research.md)
- [Neutral OpenCode context acceptance](system/25-neutral-context-benchmark.md)
- [OpenCode-only persona roster (bb-explorer/bb-librarian/bb-oracle/bb-designer/bb-fixer/bb-observer + recon/vuln-analysis/poc-verification/reports-management)](system/21-opencode-persona-roster.md)
- [Real Hunt Cases & Results](guide/case-studies.md)
- [Referee Art](referee-art.md)
- [The Agent Harness & Training Lab](guide/agents-and-memory.md)
- [The core idea: an orchestrator that never hunts](referee.md)
- [Training & evaluation gym](system/18-training-gym.md)

### :material-tag-outline: Identity (13)

- [Agent, Orchestration & Context Wiring](identity-subsystem/05-agent-and-orchestration.md)
- [Architecture](identity-subsystem/01-architecture.md)
- [Changelog / File Inventory](identity-subsystem/CHANGELOG.md)
- [Disposable Email Backend (`app/services/mailclient.py`)](identity-subsystem/04-email-backend.md)
- [Evaluation & Verification](identity-subsystem/09-evaluation.md)
- [Identity Subsystem — Documentation](identity-subsystem/README.md)
- [MCP Tools Reference](identity-subsystem/03-mcp-tools.md)
- [REST API Reference](identity-subsystem/02-api-reference.md)
- [Security, Legal & ToS](identity-subsystem/07-security-and-tos.md)
- [Test Accounts & Reports](guide/reports.md)
- [Troubleshooting](identity-subsystem/08-troubleshooting.md)
- [Upgrading & Extending](identity-subsystem/10-upgrading.md)
- [Workflows](identity-subsystem/06-workflows.md)

### :material-tag-outline: Knowledge Graph (6)

- [05 — Memory architecture (and how to upgrade it)](system/05-memory.md)
- [23 — Semantic knowledge layers (raw → entities → map)](system/23-semantic-knowledge-layers.md)
- [24 — Unified knowledge ecosystem (architecture and runbook)](system/24-unified-knowledge-ecosystem.md)
- [GraphRAG Builder](system/graphrag-builder.md)
- [Knowledge Graph & Chain Inference](guide/knowledge-graph.md)
- [Real Hunt Cases & Results](guide/case-studies.md)

### :material-tag-outline: MCP (2)

- [All 121 Portal MCP Tools](reference/mcp-tools.md)
- [MCP Tools Reference](identity-subsystem/03-mcp-tools.md)

### :material-tag-outline: Memory (6)

- [05 — Memory architecture (and how to upgrade it)](system/05-memory.md)
- [23 — Semantic knowledge layers (raw → entities → map)](system/23-semantic-knowledge-layers.md)
- [24 — Unified knowledge ecosystem (architecture and runbook)](system/24-unified-knowledge-ecosystem.md)
- [Current Work State and context assembly](agent-continuity/README.md)
- [Knowledge Graph & Chain Inference](guide/knowledge-graph.md)
- [The Agent Harness & Training Lab](guide/agents-and-memory.md)

### :material-tag-outline: Multi-Agent (9)

- [03 — Workflows: biggest to smallest](system/03-workflows.md)
- [23 — Roster, brief tooling, and new hunting agents (2026-11-03)](system/23-roster-and-brief-tooling.md)
- [Agent orchestration](agent-orchestration/README.md)
- [Agent, Orchestration & Context Wiring](identity-subsystem/05-agent-and-orchestration.md)
- [Current Work State and context assembly](agent-continuity/README.md)
- [OpenCode-only persona roster (bb-explorer/bb-librarian/bb-oracle/bb-designer/bb-fixer/bb-observer + recon/vuln-analysis/poc-verification/reports-management)](system/21-opencode-persona-roster.md)
- [Referee Art](referee-art.md)
- [The Agent Harness & Training Lab](guide/agents-and-memory.md)
- [The core idea: an orchestrator that never hunts](referee.md)

### :material-tag-outline: Operations (9)

- [08 — Development lifecycle (building bb-huge itself)](system/08-development-lifecycle.md)
- [09 — Deployment architecture](system/09-deployment.md)
- [10 — Upgrading & extension points](system/10-upgrading.md)
- [11 — Debugging: where to look, how to trace](system/11-debugging.md)
- [12 — Troubleshooting: symptom → cause → fix](system/12-troubleshooting.md)
- [17 — Adding a bug bounty platform (end-to-end runbook)](system/17-adding-a-platform.md)
- [Install & Setup](guide/setup.md)
- [Troubleshooting](identity-subsystem/08-troubleshooting.md)
- [Upgrading & Extending](identity-subsystem/10-upgrading.md)

### :material-tag-outline: Overview (2)

- [Home](index.md)
- [Why BB-Huge Pro](guide/why.md)

### :material-tag-outline: Playbook (6)

- [02 — Lifecycles (the biggest workflows)](system/02-lifecycles.md)
- [03 — Workflows: biggest to smallest](system/03-workflows.md)
- [Daily Hunt Loop](guide/daily-hunt.md)
- [Daily Hunt Playbook](hunter-guide.md)
- [Notes and methods](recon/bb-notes-and-methods.md)
- [Workflows](identity-subsystem/06-workflows.md)

### :material-tag-outline: Policy & Scope (7)

- [15 — Platform-specific report rules](system/15-platform-reporting.md)
- [20 — Recon engine (deterministic, resumable pipeline)](system/20-recon-engine.md)
- [24 — Tool-driven lanes: policy-gated offensive tooling](system/24-tool-driven-lanes.md)
- [Automated Recon & Leads](guide/recon-and-leads.md)
- [Policy Gate & Scope Guardrail](guide/rules-and-scope.md)
- [Recon Stages & Policy Matrix](reference/recon-stages.md)
- [Security, Legal & ToS](identity-subsystem/07-security-and-tos.md)

### :material-tag-outline: Practice Lab (6)

- [Evaluation & Verification](identity-subsystem/09-evaluation.md)
- [Harness engineering research → bb-huge decisions](system/19-harness-research.md)
- [Neutral OpenCode context acceptance](system/25-neutral-context-benchmark.md)
- [Test Accounts & Reports](guide/reports.md)
- [The Agent Harness & Training Lab](guide/agents-and-memory.md)
- [Training & evaluation gym](system/18-training-gym.md)

### :material-tag-outline: Recon (5)

- [20 — Recon engine (deterministic, resumable pipeline)](system/20-recon-engine.md)
- [Automated Recon & Leads](guide/recon-and-leads.md)
- [Automated reconnaissance](recon/automated-reconnaissance.md)
- [Notes and methods](recon/bb-notes-and-methods.md)
- [Recon Stages & Policy Matrix](reference/recon-stages.md)

### :material-tag-outline: Reference (8)

- [All 121 Portal MCP Tools](reference/mcp-tools.md)
- [bb CLI manual (for humans)](bb-cli-manual.md)
- [bb-huge system documentation](system/README.md)
- [Changelog / File Inventory](identity-subsystem/CHANGELOG.md)
- [Daily Hunt Playbook](hunter-guide.md)
- [MCP Tools Reference](identity-subsystem/03-mcp-tools.md)
- [Recon Stages & Policy Matrix](reference/recon-stages.md)
- [REST API Reference](identity-subsystem/02-api-reference.md)

### :material-tag-outline: Reports (6)

- [15 — Platform-specific report rules](system/15-platform-reporting.md)
- [16 — Finding HTML report export](system/16-report-export.md)
- [17 — Adding a bug bounty platform (end-to-end runbook)](system/17-adding-a-platform.md)
- [Evaluation contract](vulnerability-evaluation/02-evaluation-contract.md)
- [Pre-submission vulnerability evaluation](vulnerability-evaluation/README.md)
- [Test Accounts & Reports](guide/reports.md)

### :material-tag-outline: Setup (2)

- [09 — Deployment architecture](system/09-deployment.md)
- [Install & Setup](guide/setup.md)

### :material-tag-outline: Tooling (6)

- [23 — Roster, brief tooling, and new hunting agents (2026-11-03)](system/23-roster-and-brief-tooling.md)
- [24 — Tool-driven lanes: policy-gated offensive tooling](system/24-tool-driven-lanes.md)
- [Automated reconnaissance](recon/automated-reconnaissance.md)
- [bb CLI manual (for humans)](bb-cli-manual.md)
- [Disposable Email Backend (`app/services/mailclient.py`)](identity-subsystem/04-email-backend.md)
- [GraphRAG Builder](system/graphrag-builder.md)

### :material-tag-outline: Web App (3)

- [14 — UX & interfaces (human + agent, both at once)](system/14-ux-and-interfaces.md)
- [UX and interfaces](vulnerability-evaluation/03-ux-and-interfaces.md)
- [Web App Tour](guide/web-app.md)
