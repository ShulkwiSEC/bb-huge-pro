https://github.com/user-attachments/assets/5df00389-dd43-4966-a333-179cd6c8a90c

<h1 align="center">bb-huge</h1>

<p align="center"><img src="assets/images/target-leads.png" alt="The Target tab: hosts ranked by what looks worth testing, each lead with its evidence and the usual next step" width="900"></p>

<p align="center">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3776AB.svg">
  <img alt="MCP server" src="https://img.shields.io/badge/MCP-100%2B%20tools-7c6aff.svg">
  <img alt="Self-hosted" src="https://img.shields.io/badge/self--hosted-yes-06d6a0.svg">
  <a href="CONTRIBUTING.md"><img alt="PRs welcome" src="https://img.shields.io/badge/PRs-welcome-brightgreen.svg"></a>
</p>

bb-huge is an open-source workbench for hunting bugs with AI agents. It reads a program's policy before it sends a request, and it keeps your recon, evidence and notes from one session to the next.

<p align="center"><img src="assets/images/hero.svg" alt="A recon run on a demo program: two stages finish, two are skipped because the program's policy forbids scanning, and the run ends with three leads." width="860"></p>
<p align="center"><sub>A run on a demo program. The two skipped stages are the ones its policy rules out.</sub></p>

## Why this exists

In our own hunts the agents kept doing the same things: scanning hosts the policy ruled out, losing the thread when a chat ended, and writing confident reports with nothing behind them. bb-huge sits around the agent and deals with those, so the agent can get on with finding bugs.

## What's in it

A Flask portal, an MCP server with 100+ tools and a recon engine, with 150+ agent roles and 400+ skills on top. Programs, findings, evidence, test accounts and work claims live in the portal, so any MCP-capable agent (OpenCode, Claude Code, Codex) sees the same state. Lessons go into a memory vault that also feeds a knowledge graph. Reports can be formatted for HackerOne, Bugcrowd, Intigriti, YesWeHack, Inspectiv and Bugbounty.sa. There's also a gym, a seeded vulnerable app with a scorer, for measuring how well your agents find bugs.

```mermaid
flowchart LR
    A[Your agent<br/>OpenCode, Claude Code, Codex] -- MCP --> B[MCP server]
    B -- REST --> C[Portal<br/>programs, evidence,<br/>identities, claims]
    C --- D[(Memory vault)]
    C --- E[Recon engine<br/>24 stages]
    E -- reads --> F[Program policy<br/>and scope]
```

## Quickstart

You need Python 3.12 or newer, Git and an agent that speaks MCP. Node and `uv` are optional.

```bash
git clone https://github.com/ShulkwiSEC/bb-huge-pro.git bb-huge
cd bb-huge
./setup.sh      # prerequisites, dependencies, .env, CLI, doctor check
python run.py   # portal on http://127.0.0.1:5000
```

Connect your agent with [`.mcp.example.json`](.mcp.example.json), then add a program. The [hunter guide](documentations/hunter-guide.md) covers the first ten minutes, and each video below walks through one step.

|Step|Video|
| :--- | :--- |
|Setup: prerequisites, dependencies, CLI, the `.env` and `DEV_KEY` wizard, platform tokens, `doctor`|https://github.com/user-attachments/assets/b12b576f-8bdc-4f8f-91f5-009eb2bd1743|
|Add a program with OpenCode (run it inside `programs/`) or with ADD PROGRAM in the portal. Give it the exact program URL.|https://github.com/user-attachments/assets/4e2ede57-f93d-4175-b569-31fbfdb6280b|
|Live hunting|https://github.com/user-attachments/assets/2fca9180-5bcc-43c6-b650-ea9b4caf9ac1|

## The recon engine

Twenty-four stages, no AI in the loop. Each one commits its output atomically, so a crash or a closed laptop resumes where it stopped. Eleven stages are gated: they only run when the program's own rules allow scanning.

|Phase|Stages|
| :--- | :--- |
|Find assets|discovery (subfinder, amass, assetfinder, crt.sh, puredns, alterx), liveness (dnsx, httpx), asset_intel (wafw00f, tlsx, asnmap, favicon clusters, Shodan), cloud_assets (s3scanner, cloud_enum)|
|Map the surface|port_scan\*, tech_fingerprint, historical_urls (katana, gospider, hakrawler, gau, waybackurls, CDX, theHarvester), js_discovery|
|Dig|dir_bruteforce\*, content_fuzz\* (ffuf), source_leaks\* (git-dumper, gitleaks), api_discovery\*, static_files\*|
|Read the JavaScript|js_secret_mining, js_endpoints (jsluice), js_deep (retire.js, sourcemapper, abandoned script hosts)|
|Probe|takeover_scan\* (subzy), param_mining (ParamSpider, Arjun), vuln_probes\* (dalfox, open redirect, CORS), cve_match, cve_verify\*, misconfig_scan\* (nuclei), fuzz_bypass\*|
|Watch|change_monitor, which lists what's new since the last run of the same target|

\* gated. In param_mining only Arjun is gated.

A hit needs proof in the response body. A 200 on `/.git/HEAD` only counts if the body starts with `ref:`, and an OpenAPI hit has to parse as OpenAPI. Secrets are stored masked and stay unverified. The output is leads, and a lead doesn't become a finding until you promote it. More in the [recon engine docs](documentations/system/20-recon-engine.md).

## Rules it follows

These are enforced in code, not left to the prompt.

- Program policy is read first. If it doesn't clearly permit scanning, gated stages are skipped.
- A stated rate limit caps every tool that touches the target.
- Every result row is checked against scope and the out-of-scope list, whichever tool produced it.
- Agents attach real requests and responses before they claim anything.
- You decide what becomes a finding, and you submit it.

To see how the gate reads a program's text, paste the policy into the [policy checker](https://shulkwisec.github.io/bb-huge-pro/policy.html). It runs the real parser in your browser and uploads nothing.

bb-huge is for authorized testing. What you test is on you, so read each program's rules.

## Docs and community

The [system docs](documentations/system/README.md) cover architecture, lifecycles and deployment. If you want to contribute code, the two pages to read are [adding a platform](documentations/system/17-adding-a-platform.md) and the [recon stage guide](CONTRIBUTING.md#add-a-recon-stage). There's also a [scope-safe agent checklist](documentations/launch/scope-safe-checklist.md) that applies to any agent, not only this one.

Questions and setups go in [Discussions](../../discussions), bugs in [Issues](../../issues). Security problems in bb-huge itself belong in [SECURITY.md](SECURITY.md), privately please. Everyone follows the [Code of Conduct](CODE_OF_CONDUCT.md).

## License

[MIT](LICENSE). Third-party material in the memory vault and the skills keeps its own license, listed in [NOTICE.md](NOTICE.md).
