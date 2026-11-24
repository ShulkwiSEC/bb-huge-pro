https://github.com/user-attachments/assets/5df00389-dd43-4966-a333-179cd6c8a90c

<h1 align="center">bb-huge</h1>

<p align="center"><b>The open-source hunting workbench for AI bug bounty agents.</b><br>
Hunt with AI. Stay in scope. Keep every lead.</p>

<p align="center">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3776AB.svg">
  <img alt="MCP server" src="https://img.shields.io/badge/MCP-100%2B%20tools-7c6aff.svg">
  <img alt="Self-hosted" src="https://img.shields.io/badge/self--hosted-your%20data%20stays%20yours-06d6a0.svg">
  <a href="CONTRIBUTING.md"><img alt="PRs welcome" src="https://img.shields.io/badge/PRs-welcome-brightgreen.svg"></a>
</p>

Point your AI agent at a bug bounty program. bb-huge keeps it **inside the rules**, **remembers every hunt**, and turns
recon into **evidence-backed reports**. It is a self-hosted portal, an MCP server, a library of hunting agents and skills,
and a recon engine that reads the program's policy before it sends a single packet.

<p align="center"><img src="assets/images/target-leads.jpg" alt="The Target tab: hosts ranked by what is worth testing, each lead with its evidence and the usual next step" width="900"></p>

<p align="center"><sub>The Target tab. Hosts are ranked by what is worth testing. Every lead shows its evidence and the usual next step. (Demo data on reserved <code>.test</code> domains.)</sub></p>

## Why bb-huge

AI agents made hunting faster. They also made it easy to wander out of scope, lose the thread between sessions, and
submit reports that look right and are wrong. bb-huge is the part around the agent that fixes that.

| | You get | How |
|---|---|---|
| **Stay in scope, by construction** | No banned programs, no out-of-scope reports | Program rules are parsed. Active tools are skipped unless the policy explicitly allows scanning. A stated rate limit is obeyed. Every result row is scope-checked. |
| **Never lose a hunt** | Pick up where you stopped, days later | A checkpointed recon engine resumes after a crash. Programs, findings, identities and evidence live in one portal. A memory vault keeps what you learned. |
| **Reports that survive triage** | Fewer N/A and duplicate closures | Evidence is required before a claim. Pre-submission evaluation, duplicate search and platform-specific formatting for six platforms. |

## What is inside

- **Recon engine.** 24 deterministic stages, zero AI tokens, resumable. 11 of them are policy-gated. [Details below](#the-recon-engine).
- **Portal and MCP server.** A Flask portal plus 100+ MCP tools. Any MCP-capable agent works on the same programs, identities, evidence and claims.
- **Agents and skills.** 150+ specialist hunting agents and 400+ skills routed by task. An orchestrator that never hunts, and portal claims so no two agents duplicate work.
- **Memory vault.** A durable, queryable knowledge base and graph. Lessons survive the chat.
- **Identity subsystem.** Provision and track test accounts for multi-user and access-control testing.
- **Platforms.** HackerOne, Bugcrowd, Intigriti, YesWeHack, Inspectiv and Bugbounty.sa.
- **Training gym.** A seeded vulnerable range and scorer to measure how well your agents actually find bugs.

## How it fits together

```mermaid
flowchart LR
    A[Your AI agent<br/>OpenCode / Claude Code / Codex] -- MCP --> B[bb-huge MCP server]
    B -- REST --> C[Portal<br/>programs, findings, evidence,<br/>identities, claims]
    C --- D[(Memory vault<br/>+ knowledge graph)]
    C --- E[Recon engine<br/>24 stages, policy-gated]
    E -- reads --> F[Program rules<br/>scope and policy]
    C -- formats --> G[Platform reports]
```

## Quickstart

You need Python 3.12+, Git, and an AI agent that speaks MCP (optional: Node and `uv`).

```bash
git clone https://github.com/ShulkwiSEC/bb-huge-pro.git bb-huge
cd bb-huge
./setup.sh          # checks prerequisites, installs dependencies, writes .env, links the CLI, runs the doctor
python run.py       # starts the portal
```

Then connect your agent over MCP (see [`.mcp.example.json`](.mcp.example.json)) and add your first program. The
[Hunter Guide](documentations/hunter-guide.md) walks through it in ten minutes.

| Walkthrough | Video |
| :--- | :--- |
| Setup and installation: prerequisites, dependencies, CLI, `.env`/`DEV_KEY` wizard, platform tokens, `doctor` | https://github.com/user-attachments/assets/b12b576f-8bdc-4f8f-91f5-009eb2bd1743 |
| Add a program with OpenCode (recommended: run opencode inside `programs/`) or with **ADD PROGRAM** in the portal. Give the exact program URL. | https://github.com/user-attachments/assets/4e2ede57-f93d-4175-b569-31fbfdb6280b |
| Live hunting with bb-huge | https://github.com/user-attachments/assets/2fca9180-5bcc-43c6-b650-ea9b4caf9ac1 |

## The recon engine

One command runs a program's whole recon flow. Each stage commits its output atomically, so a crash or a closed laptop
resumes where it stopped. **Gated** stages only run when the program's own rules allow scanning.

| Phase | Stages (tools) | Gated |
|---|---|---|
| **Find assets** | `discovery` (subfinder, amass, assetfinder, crt.sh, puredns, alterx) · `liveness` (dnsx, httpx) · `asset_intel` (wafw00f, tlsx, asnmap, favicon clusters, Shodan) · `cloud_assets` (s3scanner, cloud_enum) | |
| **Map the surface** | `port_scan` (naabu) · `tech_fingerprint` (WhatWeb) · `historical_urls` (katana, gospider, hakrawler, gau, waybackurls, CDX, theHarvester) · `js_discovery` (subjs) | `port_scan` |
| **Dig** | `dir_bruteforce` (dirb) · `content_fuzz` (ffuf dirs and vhosts) · `source_leaks` (`.git`, `.env`, git-dumper, gitleaks) · `api_discovery` (OpenAPI, GraphQL, actuator) · `static_files` (backups, dumps, archives) | all five |
| **Read the JavaScript** | `js_secret_mining` · `js_endpoints` (jsluice, source maps) · `js_deep` (secrets, retire.js, sourcemapper, abandoned script hosts) | |
| **Probe** | `takeover_scan` (subzy) · `param_mining` (ParamSpider, Arjun) · `vuln_probes` (dalfox, open redirect, CORS) · `cve_match` (NVD) · `cve_verify` and `misconfig_scan` (nuclei) · `fuzz_bypass` (403/401 bypass) | `takeover_scan`, `vuln_probes`, `cve_verify`, `misconfig_scan`, `fuzz_bypass`, Arjun |
| **Watch** | `change_monitor`: what is new since the last run of the same target | |

A hit needs **content proof**, not a status code: a real OpenAPI document, a real `.git/HEAD`, an archive's magic bytes.
Secrets are stored masked and stay unverified. Output is **leads**, shown in the Target tab with the evidence and a
suggested next step. Nothing becomes a finding until a human says so. See the [recon engine docs](documentations/system/20-recon-engine.md).

## Safety by design

bb-huge is built for **authorized testing only**.

- **Rules before requests.** Program policy is read first. No explicit permission means no scan.
- **Scope on every row.** Out-of-scope hosts are dropped no matter which tool found them.
- **Rate limits are respected.** A stated ceiling caps every tool that talks to the target.
- **Evidence or it didn't happen.** Agents must attach real requests and responses.
- **Humans decide.** Pipelines produce leads. You promote them to findings and you submit.
- **Your data stays with you.** Self-hosted. Keys live in your `.env`.

You are responsible for what you test. Only test programs you are authorized to test, and follow each program's rules.

## Documentation

| Start here | |
|---|---|
| [Hunter Guide](documentations/hunter-guide.md) | Connect an agent and start hunting |
| [System documentation](documentations/system/README.md) | Architecture, lifecycles, components, memory, deployment |
| [Recon engine](documentations/system/20-recon-engine.md) | The pipeline, its state machine and its stages |
| [Agent orchestration](documentations/agent-orchestration/README.md) · [The referee](documentations/referee.md) | How agents coordinate without stepping on each other |
| [Adding a platform](documentations/system/17-adding-a-platform.md) | Plug in another bug bounty platform |
| [Training gym](documentations/system/18-training-gym.md) | Measure and improve your agents |
| [Positioning and launch kit](documentations/launch/) | Why bb-huge exists and how we talk about it |

## Community

- **Questions and ideas:** [Discussions](../../discussions). Show us your setup and your hunts.
- **Bugs and feature requests:** [Issues](../../issues), using the templates.
- **Security issues in bb-huge itself:** see [SECURITY.md](SECURITY.md). Please report privately.
- **Contributing:** [CONTRIBUTING.md](CONTRIBUTING.md). New recon stages, platforms and skills are especially welcome.
- **Conduct:** [Code of Conduct](CODE_OF_CONDUCT.md).

## License

[MIT](LICENSE). Third-party material in the memory vault and skills keeps its own licenses; see [NOTICE.md](NOTICE.md).
