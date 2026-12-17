---
title: Home
description: BB-Huge Pro — a self-hosted bug bounty workbench for hunters and AI security engineers, backed by verified operational telemetry across 84 programs, 1.06M+ endpoints, typed Knowledge Graph v9, and a multi-agent Harness.
hide:
  - navigation
  - toc
tags:
  - Overview
  - Guide
---

# BB-Huge Pro

### Engineering AI agents that find, chain, and prove real bugs.

**BB-Huge Pro** is the self-hosted bug bounty workbench built for **hunters** and **AI security engineers** — combining a **typed Knowledge Graph (v9)** with exploit-chain inference, a **multi-agent Harness**, **24-stage deterministic recon**, **121 portal MCP tools**, and a **Practice Lab** *(the Pro edition — distinct from public [ShulkwiSEC/bb-huge](https://github.com/ShulkwiSEC/bb-huge/))*.

[Quick Start via Claude :material-rocket-launch:](#quick-start-via-claude){ .md-button .md-button--primary }
[Real Hunt Cases :material-bug-check:](guide/case-studies.md){ .md-button }
[Knowledge Graph :material-graph-outline:](guide/knowledge-graph.md){ .md-button }
[Open Slides :material-presentation-play:](slides/){ .md-button }

## Battlefield telemetry (live workbench numbers)

<div class="grid cards" markdown>

-   :material-radar:{ .lg .middle } **1,063,392 Endpoints · 11,063 Assets**

    ---

    Mapped across **84 programs** and **2,218 recon jobs** (`22,004` recon entries) with zero LLM tokens burned on discovery.

-   :material-filter-variant:{ .lg .middle } **2,270 → 122 → 34 Funnel**

    ---

    Real signal-to-bug discipline: **2,270** raw observations narrowed to **122** hypotheses and **34** logged findings (`291` proof artifacts, `37` test identities).

-   :material-bug-check:{ .lg .middle } **14 Confirmed · 2 Reported**

    ---

    Full unfiltered breakdown of `34` findings: **3 Critical · 8 High · 19 Medium · 4 Low** (`11` in review, `1` duplicate, `6` N/A).

-   :material-shield-check:{ .lg .middle } **525 / 763 Active Stages Blocked**

    ---

    Across **882 evaluated runs** (`23` programs), code-enforced `tool_policy.py` stopped **68.8%** of disallowed active probes before traffic left the box.

-   :material-flask-outline:{ .lg .middle } **8/8 Gym Caught · 0/58 False Alarms**

    ---

    Content-proof detection eliminated all **58/58** wildcard catch-all false positives, verified across **488** automated tests and **49** evaluation runs.

-   :material-graph-outline:{ .lg .middle } **1,690 KB Sources · 545 Graph Reviews**

    ---

    Typed Hunt Graph v9 (**52** predicates), **423** on-demand skills, **121** MCP tools, and **110** human-in-the-loop Operator Inbox handoffs.

</div>

!!! note "Where these numbers come from (zero simulated stats)"
    Every figure above is an exact aggregate count from our live workbench database (`bb_huge.db`, including duplicates and N/A closures with nothing hidden) and the committed operational evaluation dataset (`site/data/evaluation.json`, measured `2026-10-07` → `2026-11-24`). No client target names are disclosed.

---

## See BB-Huge Pro in action

Switch tabs to inspect the live Sigma.js Hunt Graph, real business-logic captures, confirmed findings, and cross-host exploit-chain inference:

=== "3-Layer Hunt Graph & Cypher"

    ![Live interactive Sigma.js Hunt Graph inside the BB-Huge Pro portal](assets/ui/hunt-graph.webp)

    Query observed target facts (`bb_program_<slug>`), semantic enrichments (`bb_semantic_<slug>`), and curated playbooks (`bb_approved_shared`: PayloadsAllTheThings, HowToHunt, AllAboutBugBounty, Sec-88) in bounded `≤ 300`-node neighborhoods:

    ```cypher
    MATCH (a:Endpoint)-[r:ENABLES_CROSS_HOST_CHAIN]->(b:Endpoint)
    WHERE r.confidence >= 0.35 AND r.invalidated_at IS NULL
    OPTIONAL MATCH (b)-[:SUGGESTS_TESTING]->(t:Technique)
    RETURN a.url, b.url, r.rule, r.because, collect(t.name)
    ORDER BY r.confidence DESC LIMIT 10;
    ```

    [:octicons-arrow-right-24: Deep dive into the Knowledge Graph](guide/knowledge-graph.md)

=== "Business Logic Capture"

    ![BB-Huge Pro Intelligence view capturing live payment sandbox cookie flip observation](assets/ui/intelligence.webp)

    Zero scanner signatures — JS bundle inspection surfaced `sandbox_payment=true`, tested it on `PUT /prebookings/sessions/{sid}/user_input`, confirmed server-side `is_sandbox` mutation via `GET /payment_data`, and paused in **Operator Inbox** before touching live payment execution.

    [:octicons-arrow-right-24: Explore the Web App Tour](guide/web-app.md)

=== "Confirmed Findings (34)"

    ![BB-Huge Pro Findings Registry tracking confirmed findings with CWE, CVSS, and proof tags](assets/ui/findings.webp)

    Verified bug classes tracked with paired HTTP diffs and standalone PoC scripts (**14** Confirmed · **2** Reported · **3** Critical · **8** High): **CWE-89 SQLi** (CVSS 8.8), **CWE-306 Unauth CMS File Write** (CVSS 8.2), **OAuth Redirect Theft + Session Fixation**, **Anon-Minted JWT Auth Bypass**, **Stencil Path Traversal**, and **Dangling Unbounce Takeover**.

    [:octicons-arrow-right-24: Inspect verified findings](guide/case-studies.md#confirmed-findings-portfolio-in-production)

=== "Cross-Host ATO Chain"

    ![Hunt Graph inferring a cross-host Account Takeover chain between api.acme-demo.test and account.acme-demo.test](assets/hunt-graph.jpg){ width="540" }

    Two isolated observations on separate subdomains are bridged automatically by `app/services/graph_infer.py` and dispatched to `combinator-hunter`:

    ```text
    GET  api.acme-demo.test/v2/profile/lookup       ──[ LEAKS_FIELD_FROM_INPUT: uuid (0.85) ]──▶ uuid
    POST account.acme-demo.test/api/account/recover ──[ ACCEPTS_PARAM: uuid (0.90)          ]──▶ uuid
      ↳ inferred: SATISFIES_REQUIRED_PARAM → ENABLES_CROSS_HOST_CHAIN → COMPLETES_ATTACK_CHAIN (ATO)
    ```

    [:octicons-arrow-right-24: Read the full chain trace](guide/case-studies.md)

---

## How the workbench fits together

```mermaid
flowchart LR
    R["24-Stage Recon<br/>Zero LLM tokens · SHA-256"] --> G["Typed Hunt Graph v9<br/>52 predicates · graph_infer.py"]
    G --> F["3-Layer FalkorDB<br/>Raw · Semantic · Shared KB"]
    F --> H["Agent Harness<br/>Referee · 16+ Hunters · 423 Skills"]
    H --> I["Dual-Session Proof<br/>Attacker / Victim · HTTP Pairs"]
    I --> P["Portal & 6-Platform Reports<br/>121 MCP Tools · Operator Inbox"]
    H -. "70/30 scorecard" .-> L["Practice Lab (gym/)<br/>bb_gym.py · bb_train.py"]
```

---

## Choose your track

=== "I'm a Bug Bounty Hunter"

    <div class="grid cards" markdown>

    -   :material-bug-check:{ .lg .middle } **Real Hunt Cases & Results**

        ---

        Cross-host ATO chains, business-logic cookie flips, confirmed portal findings, and real hunt traces.

        [:octicons-arrow-right-24: Open Case Studies](guide/case-studies.md)

    -   :material-monitor-dashboard:{ .lg .middle } **7-View Portal & 24-Stage Recon**

        ---

        Dashboard, Target Surface leads, Sigma.js Hunt Graph, Intelligence ladder, Operator Inbox, and zero-token recon.

        [:octicons-arrow-right-24: Web App Tour](guide/web-app.md) · [:octicons-arrow-right-24: Recon](guide/recon-and-leads.md)

    -   :material-account-key-outline:{ .lg .middle } **Dual Identities & Platform Reports**

        ---

        Isolated Attacker/Victim sessions, paired HTTP diffs, and pre-submission scoring for 6 bounty platforms.

        [:octicons-arrow-right-24: Accounts & Reports](guide/reports.md)

    </div>

=== "I'm an AI Security Engineer"

    <div class="grid cards" markdown>

    -   :material-graph-outline:{ .lg .middle } **Knowledge Graph & Chain Inference**

        ---

        52 typed directional predicates, `BANNED_PREDICATES`, confidence ceilings, `graph_infer.py`, and 3-layer FalkorDB GraphRAG.

        [:octicons-arrow-right-24: Knowledge Graph Deep Dive](guide/knowledge-graph.md)

    -   :material-robot-outline:{ .lg .middle } **The Agent Harness & 121 MCP Tools**

        ---

        Lead Referee separation of duties, 423 on-demand skills, `bb-context assemble`, 3-angle poll, and AST-synced MCP reference.

        [:octicons-arrow-right-24: The Harness](guide/agents-and-memory.md) · [:octicons-arrow-right-24: 121 MCP Tools](reference/mcp-tools.md)

    -   :material-flask-outline:{ .lg .middle } **Practice Lab (`gym/`) & Benchmarks**

        ---

        Local vulnerable target range, `bb_gym.py` 70/30 scorecards, and `bb_train.py` continuous skill-improvement loop.

        [:octicons-arrow-right-24: Training Gym Architecture](system/18-training-gym.md)

    </div>

---

## Quick start (via Claude)

Paste this prompt into a fresh **Claude Code** session — Claude clones **BB-Huge Pro**, walks you interactively through `./setup.sh` (deps, CLI link, `.env` + `DEV_KEY`, optional platform keys & FalkorDB stack, `doctor`), starts the portal, and initializes your first scoped program:

```text
Set up BB-Huge Pro end-to-end on this machine:
1. Clone https://github.com/ShulkwiSEC/bb-huge-pro.git and cd bb-huge-pro.
2. Run ./setup.sh interactively — install Python & harness deps, link bb-huge,
   create .env + DEV_KEY, ask which optional platform keys I want, and run doctor.
3. Ask whether to install the FalkorDB Knowledge Graph stack and print my
   Browser URL + credentials if enabled.
4. Start the portal (`python run.py`) and initialize my first target with `/bb-huge init`.
```

[Full 10-Step Claude Setup Prompt :material-arrow-right:](guide/setup.md){ .md-button .md-button--primary }
[All 24 Recon Stages](reference/recon-stages.md){ .md-button }
[Topic Explorer & Tags](tags.md){ .md-button }
[Presentation Slides](slides/){ .md-button }
