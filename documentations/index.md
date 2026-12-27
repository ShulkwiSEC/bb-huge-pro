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

=== "Capabilities & Findings (34)"

    | Capability | CWE / Peak CVSS | Battlefield Status | Verified Proof Pattern |
    |---|---|---|---|
    | **Pre-Auth RCE & CVE Exploitation** | `CWE-290` · `CWE-78` · **9.8** | **1** confirmed · `2` logged | Pre-auth Exchange RPS chain (`CVE-2021-34473` / `CVE-2021-34523`) & command injection |
    | **SQL Injection (Auth & Anon)** | `CWE-89` · **8.8** | **2** confirmed · `2` logged | Error-based + boolean-blind HSQLDB extraction & anonymous SQLi PoC |
    | **Auth Bypass & Missing Auth** | `CWE-306` · `CWE-862` · `CWE-798` · **8.2** | **3** confirmed · **1** reported · `6` logged | Anon-minted JWT API bypass, canary+readback unauth CMS file write, hardcoded creds |
    | **Path Traversal & File Upload** | `CWE-22` · `CWE-434` · **7.5** | **2** confirmed · `1` dup · `3` logged | `CVE-2019-14322` credential read, source-code path traversal, unrestricted upload |
    | **IDOR & Broken Access Control** | `CWE-639` · **5.3** | **2** confirmed · `3` logged | Dual-session Attacker/Victim object access (`129` access-control signals) |
    | **OAuth & Session Flaws** | `CWE-601` · `CWE-384` · `CWE-614` · **6.1** | **3** confirmed · `4` logged | `redirect_uri` auth-code theft, zero-click session fixation, cookie flags |
    | **Business Logic & State Abuse** | `CWE-841` · `CWE-770` · **7.5** | `21` signals · `2` logged | Live `sandbox_payment` cookie flip (`is_sandbox` state mutation) & workflow probes |
    | **Subdomain Takeover & Info Leaks** | `CWE-650` · `CWE-200` · `CWE-532` · `CWE-209` · **6.5** | **1** confirmed · **1** reported · `9` logged | Dangling Unbounce takeover, unpublished CMS drafts, Zimbra/SMTP & log leaks |

=== "Pipeline & Agent Benchmarks"

    | Capability | Battlefield Scale | Control / Verification |
    |---|---|---|
    | **Deterministic Reconnaissance** | **1,063,392** endpoints · **11,063** assets · **84** programs | **2,218** recon jobs (`22,004` entries) · **0 LLM tokens** |
    | **Content-Proof Signal Filtering** | **0 / 60** false alarms on wildcard catch-alls | vs **60 / 60** false positives on status-code scanners |
    | **Signal-to-Finding Discipline** | **2,270** obs → **122** hypotheses → **34** findings | **14** confirmed · **2** reported · `11` open · `1` dup · `6` N/A |
    | **Knowledge Graph & Inference** | **52** typed predicates · **545** GraphRAG reviews | **1,690** KB sources · **423** skills · **121** MCP tools |
    | **Policy & Scope Guardrail** | **525 / 763** (`68.8%`) disallowed active stages blocked | Measured across **882** evaluated runs (**23** programs) |
    | **Practice Lab (`gym/`) & Eval** | **8 / 8** seeded bugs caught · **49** eval runs | **488** automated tests · **37** test identities · **110** inbox handoffs |

=== "Signal Categories (2,270)"

    | Observation Category | Signals Captured | Share |
    |---|---:|---:|
    | **Reconnaissance & Surface (`recon`)** | **1,857** | `81.8%` |
    | **Access Control (`access_control`)** | **129** | `5.7%` |
    | **Authentication (`auth`)** | **124** | `5.5%` |
    | **Input Handling (`input_handling`)** | **82** | `3.6%` |
    | **Other / Misc (`other`)** | **32** | `1.4%` |
    | **Application Behavior (`behavior`)** | **23** | `1.0%` |
    | **Business Logic (`business_logic`)** | **21** | `0.9%` |
    | **Rate Limiting (`rate_limit`)** | **2** | `0.1%` |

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

---

## Star History & GitHub Trends

Track live adoption across both **[ShulkwiSEC/bb-huge](https://github.com/ShulkwiSEC/bb-huge)** (Public) and **[ShulkwiSEC/bb-huge-pro](https://github.com/ShulkwiSEC/bb-huge-pro)** (Pro):

[![BB-Huge & BB-Huge Pro Star History](https://api.star-history.com/svg?repos=shulkwisec%2Fbb-huge%2Cshulkwisec%2Fbb-huge-pro&type=Date&theme=dark)](https://star-history.com/#ShulkwiSEC/bb-huge&ShulkwiSEC/bb-huge-pro&Date)

[Star on GitHub :material-star:](https://github.com/ShulkwiSEC/bb-huge-pro){ .md-button .md-button--primary }
[OSSInsight Analytics](https://ossinsight.io/analyze/ShulkwiSEC/bb-huge-pro){ .md-button }
[Star History](https://star-history.com/#ShulkwiSEC/bb-huge&ShulkwiSEC/bb-huge-pro&Date){ .md-button }
[Join Discord](https://discord.gg/M4Wd5DAZMw){ .md-button }
