# Go-Viral Launch Playbook (Same-Day Velocity Blitz)

GitHub Trending and Trendshift rank repositories by **24-hour star and fork velocity**, not total age or code quality. A great repo that gets 3 stars a day never trends; the same repo getting 80 to 200+ stars in a single 24-hour window hits **GitHub Trending (Python)** and **Trendshift**, which then feeds organic traffic for days.

Both repositories (`ShulkwiSEC/bb-huge-pro` and `ShulkwiSEC/bb-huge`) now have:
- High-converting READMEs with real verified numbers, visual demos, architecture diagrams, and Pro vs Public cross-promotion
- Dual-repo dark/light **Star History**, **OSSInsight**, **Trendshift**, **GitHub Trending**, **Views (`hits.sh`)**, and **Contributors (`contrib.rocks`)**
- Maximum **20 high-search GitHub Topics** and sharper descriptions
- `glama.json` (MCP directory ownership) and `CITATION.cff` (native GitHub citation box)

Execute the checklist below **in one focused 24-hour window** to concentrate traffic and trigger the trending algorithms.

---

## Step 0: Two 10-Second GitHub UI Settings (Do First)

GitHub's API cannot set these two items; click them directly before sharing any link:

1. **Upload the Social Preview image for `bb-huge-pro`** (right now `bb-huge-pro` shows GitHub's plain default card on X, Reddit, HN, and Discord):
   - Open `https://github.com/ShulkwiSEC/bb-huge-pro/settings`
   - Scroll to **Social preview** -> **Edit** -> **Upload an image**
   - Upload `assets/images/social-preview.jpg` (1280x640, already built and ready in this repo)
2. **Pin `bb-huge-pro` on your GitHub profile** (`https://github.com/ShulkwiSEC`):
   - Click **Customize your pins** -> check `ShulkwiSEC/bb-huge-pro` right next to `ShulkwiSEC/bb-huge`

---

## Step 1: Coordinated 24-Hour Launch Order

| Window | Channel | Goal |
|---|---|---|
| **T+0:00** (US morning, ~14:00 UTC) | **Show HN** + immediately post your First Comment | Technical credibility + highest single-day GitHub star spike |
| **T+0:15** | **X / Twitter Thread** (with video/GIF + screenshots) | Security researcher & bug bounty community virality |
| **T+0:30** | **Reddit** (`r/bugbounty`, `r/ClaudeAI`, `r/LocalLLaMA`) | Targeted practitioner traffic across 3 high-converting subs |
| **T+1:00** | **Bug Bounty & AI Discords** (NahamSec, Bugcrowd, HackerOne, Intigriti, OpenCode, MCP) | Direct active hunters who star immediately |
| **T+1:30** | **LinkedIn** single post | AppSec engineers & security leads |
| **T+2:00** | **MCP Directories** (Glama, mcp.so, PulseMCP, Smithery, Official MCP Registry) | Permanent search traffic from Claude/Cursor/Codex users |
| **T+3:00** | **Awesome-List PRs** (5 to 10 high-star security & MCP repos) | Long-tail compounding stars every week |
| **T+0 to T+4h** | **Reply fast to every comment/issue** | Comment velocity boosts HN, Reddit, and X ranking |

---

## Step 2: Copy-Paste Launch Posts

### 1. Hacker News (Show HN)

Submit at: `https://news.ycombinator.com/submit`

**URL:** `https://github.com/ShulkwiSEC/bb-huge-pro`

**Title (79 chars):**
```text
Show HN: BB-Huge Pro - Self-hosted AI bug bounty workbench with policy gates
```

**First comment (post immediately after submitting):**
```text
Hi HN, I built BB-Huge Pro (MIT, self-hosted Python) because every AI bug bounty setup I ran failed in the same three ways: the agent drifted out of scope, forgot everything between sessions, and wrote confident reports without proof.

Instead of wrapping an LLM around raw scanners, BB-Huge Pro puts a deterministic layer around any MCP-capable agent (OpenCode, Claude Code, Codex, Gemini CLI):

1. Policy Gate + ScopeGuard: Before any active stage runs (port scans, fuzzing, nuclei), the engine parses the program's policy text. Silence defaults to deny, stated rate limits cap tools, and every result row is checked against scope exclusions. Across 882 evaluated runs on 23 programs, it automatically blocked 525 of 763 disallowed active stages (68.8%).
2. Zero-token checkpointed recon: 24 deterministic stages with SHA-256 checkpoints so a crashed or closed laptop resumes cleanly. Measured across 84 programs and 1,063,392 endpoints, content-proof validation (requiring a real OpenAPI doc, real .git/HEAD, or magic bytes instead of HTTP 200) gave 0/60 false alarms on wildcard catch-all hosts.
3. Typed Knowledge Graph v9 + 3-layer FalkorDB GraphRAG: Observed facts use 52 typed predicates, and an inference pass bridges isolated low-severity observations across different subdomains into attack chains (e.g., an unauthenticated UUID leak on api.* feeding an account recovery endpoint on account.*).
4. Leads, not findings: Recon and agents create evidence-backed leads and hypotheses. Dual-session Attacker/Victim testing verifies access-control bugs, and a human promotes and submits every report.

There is also a lighter starter edition (ShulkwiSEC/bb-huge, 350+ multi-domain skills across Web/Mobile/Binary/Source) if you just want the MCP server and skill pack without FalkorDB or the full harness.

Honest limits: authorized testing only, setup takes a few minutes (`./setup.sh`), and policy text parsing still hits weird edge-case wording from real programs. If you hunt for real, I would love feedback on policy phrasings your tools mishandle (we are collecting examples in issue #14).

Repo: https://github.com/ShulkwiSEC/bb-huge-pro
Docs & real case studies: https://shulkwisec.github.io/bb-huge-pro/guide/case-studies/
```

---

### 2. X / Twitter Viral Thread (7 Posts)

Post as a single thread. Attach the exact local media listed under each post so X's algorithm boosts dwell time and bookmarks.

**Post 1** *(Attach `assets/images/bb-huge-cadence.gif` or `assets/videos/bb-huge.mp4`)*
```text
I open-sourced BB-Huge Pro (MIT) — a self-hosted AI bug bounty workbench that enforces program rules, chains cross-host exploits via Knowledge Graph v9, and remembers every hunt.

Measured across 84 programs & 1.06M+ endpoints:
- 525/763 disallowed active stages blocked automatically
- 0/60 false alarms on wildcard catch-alls
- 34 real findings (up to CVSS 9.8 Pre-Auth RCE & CVSS 8.8 SQLi)

Here is how it works under the hood (thread):
```

**Post 2** *(Attach `assets/images/social-preview.jpg`)*
```text
1/ Why plain AI agents get hunters banned:

Give an agent a terminal and a target, and sooner or later it runs nuclei or a port scan on a program that bans automated scanners.

BB-Huge Pro parses the program policy before sending active traffic. No explicit permission = stage skipped. Rate limits are enforced. Every output row passes through ScopeGuard.
```

**Post 3** *(Attach `assets/images/hunt-graph.jpg`)*
```text
2/ Single scanners miss chains because each piece looks low severity on its own.

BB-Huge Pro stores observed facts in a typed Knowledge Graph (52 predicates + 3-layer FalkorDB GraphRAG).

An unauthenticated UUID leak on api.* and a recovery endpoint on account.* get linked automatically into an Account Takeover chain, then handed to a specialist agent to verify with isolated Attacker/Victim sessions.
```

**Post 4** *(Attach `assets/images/target-leads.jpg`)*
```text
3/ Zero AI slop in triage:

- 24 deterministic recon stages run with 0 LLM tokens and SHA-256 crash checkpoints
- Hits require content proof (real OpenAPI doc, real .git/HEAD, magic bytes) — 0/60 false positives on catch-all hosts
- Output is ranked Leads with raw evidence and a next step. Nothing becomes a report without a human.
```

**Post 5**
```text
4/ Works with the agent you already use:

- 121 MCP tools (OpenCode, Claude Code, Codex, Gemini CLI)
- 423 security skills loaded on demand by a router
- Referee orchestrator that coordinates 16+ specialist hunters via portal claims so agents never duplicate work
- Built-in Practice Lab (gym/) with seeded vulnerable targets (8/8 caught in evals)
```

**Post 6**
```text
5/ Two editions, both 100% local & MIT open source:

- BB-Huge Pro (full Knowledge Graph v9, FalkorDB GraphRAG, 24-stage recon, 121 MCP tools, Practice Lab):
  https://github.com/ShulkwiSEC/bb-huge-pro

- BB-Huge Public (lightweight starter hub + 350+ skills across Web, Mobile, Binary & Source):
  https://github.com/ShulkwiSEC/bb-huge

Docs & real case studies: https://shulkwisec.github.io/bb-huge-pro/
```

**Post 7**
```text
6/ You can even paste one prompt into Claude Code and let it clone, run ./setup.sh, configure your local portal, and verify everything with `doctor`.

If you hunt with AI agents: what is the weirdest scope or automation rule a program has written that your tools got wrong? Drop it below and we will add it to the policy gate.
```

---

### 3. Reddit Posts

#### A. `r/bugbounty`
**Title:**
```text
I built an open-source, self-hosted AI bug bounty workbench that parses program policies before scanning (MIT, 121 MCP tools, Knowledge Graph chain inference)
```
**Body:**
```text
Most AI agent setups for bug bounty break in the same ways: the agent runs active scanners against a program that forbids automation, forgets everything when the chat closes, or flags HTTP 200 catch-alls as findings.

I open-sourced **BB-Huge Pro** (MIT, 100% local/self-hosted) to fix the plumbing around your agent (OpenCode, Claude Code, Codex, Gemini CLI):

- **Program Policy Gate + ScopeGuard:** Reads the program rules before running active stages (port scans, fuzzing, nuclei). Across 882 evaluated runs on 23 programs, it blocked 525 of 763 disallowed active stages automatically and respected stated rate limits.
- **24-stage deterministic recon (0 LLM tokens):** Crash-resumable with SHA-256 checkpoints. Content-proof validation (requiring real `.git/HEAD`, real OpenAPI specs, or magic bytes) produced 0/60 false alarms on wildcard catch-alls.
- **Typed Knowledge Graph v9 + FalkorDB GraphRAG:** Connects observations across subdomains into exploit chains (for example, bridging a UUID leak on `api.*` to an account recovery endpoint on `account.*`).
- **Leads, not auto-submitted reports:** Everything produces evidence-backed leads and dual-session Attacker/Victim proof. A human reviews and submits every report.
- **121 MCP tools + 423 on-demand skills + Practice Lab (`gym/`):** Real runs across 84 programs (1.06M+ endpoints) surfaced 34 tracked findings including authenticated/anonymous SQLi, unauthenticated CMS file write, OAuth redirect theft + session fixation, and business-logic cookie flips.

Repo (Pro): https://github.com/ShulkwiSEC/bb-huge-pro
Lighter starter edition (Web/Mobile/Binary/Source, 350+ skills): https://github.com/ShulkwiSEC/bb-huge
Case studies & architecture docs: https://shulkwisec.github.io/bb-huge-pro/guide/case-studies/

Question for hunters here: what automation or rate-limit phrasings in real program policies do your tools usually misread? I am collecting real examples to harden the policy parser.
```

#### B. `r/ClaudeAI`
**Title:**
```text
Open-sourced a 121-tool MCP bug bounty workbench for Claude Code (Knowledge Graph v9, FalkorDB GraphRAG, 423 routed security skills, 1-prompt install)
```
**Body:**
```text
I have been using Claude Code and OpenCode for authorized bug bounty hunting and kept hitting context loss, scope-safety risks, and agent collisions when running multiple sessions.

So I built and open-sourced **BB-Huge Pro** (MIT, 100% self-hosted):

- **121 MCP tools** wired to a local portal so Claude Code keeps persistent state across programs, assets, endpoints, observations, hypotheses, test accounts, and evidence.
- **423 security skills** loaded on demand by a router rather than dumping everything into the context window.
- **24-stage deterministic recon (0 LLM tokens)** with crash checkpoints and an automatic policy gate that blocks disallowed active scans (525/763 blocked across 882 real runs).
- **Typed Knowledge Graph v9 + 3-layer FalkorDB GraphRAG** that infers cross-host exploit chains from separate low-severity observations.
- **1-prompt setup:** The README includes a copy-paste Claude Code prompt that clones the repo, runs `./setup.sh`, configures `.env`, runs `doctor`, and initializes your first scoped program.

Pro repo: https://github.com/ShulkwiSEC/bb-huge-pro
Lightweight edition (350+ skills, 35+ MCP tools): https://github.com/ShulkwiSEC/bb-huge
Docs: https://shulkwisec.github.io/bb-huge-pro/

Happy to answer questions about routing 400+ skills cleanly or designing a 121-tool MCP server without bloating tool context.
```

#### C. `r/LocalLLaMA` (or `r/mcp`)
**Title:**
```text
BB-Huge Pro: 100% self-hosted AI security workbench with 121 MCP tools, 3-layer FalkorDB GraphRAG, and zero-token deterministic recon (MIT)
```
**Body:**
```text
Sharing an open-source architecture I built for running AI security agents locally without cloud lock-in or wasted token burn:

- **Zero-token recon layer:** 24 deterministic stages handle discovery, liveness, JS mining, and content-proof filtering before an LLM ever sees a prompt (1,063,392 endpoints indexed across 84 programs, 0/60 false positives on catch-all wildcards).
- **3-layer FalkorDB GraphRAG:** Separates raw target facts (`bb_program_<slug>`), semantic enrichments (`bb_semantic_<slug>`), and shared curated security playbooks (`bb_approved_shared`), queried in bounded <=300-node neighborhoods.
- **Typed Knowledge Graph v9 (52 predicates):** Automatically derives cross-host attack chains with rule IDs and premise provenance.
- **121 MCP tools + Referee multi-agent harness:** Any MCP client (Claude Code, OpenCode, Codex, Gemini CLI) shares the same local SQLite/FalkorDB state and coordinates via claims.
- **Local Practice Lab (`gym/`):** Seeded vulnerable targets with automated 70/30 scorecards for benchmarking local or cloud models (8/8 seeded bugs caught).

Repo: https://github.com/ShulkwiSEC/bb-huge-pro
Lightweight MCP edition: https://github.com/ShulkwiSEC/bb-huge
GraphRAG & Knowledge Graph docs: https://shulkwisec.github.io/bb-huge-pro/guide/knowledge-graph/
```

#### D. `r/netsec` (Link post ONLY — strict technical rules)
- **Submit as Link Post to:** `https://shulkwisec.github.io/bb-huge-pro/guide/knowledge-graph/`
- **Title:**
```text
Inferring Cross-Host Bug Bounty Exploit Chains with a 52-Predicate Knowledge Graph and 3-Layer FalkorDB GraphRAG (Open Source)
```

---

### 4. LinkedIn Single Post
```text
AI agents made security testing faster, and also made it much easier to drift out of scope, lose state between sessions, and flood triage teams with unverified noise.

I just open-sourced BB-Huge Pro (MIT, self-hosted) — the workbench around the agent for authorized bug bounty hunting and AI security engineering.

Three engineering decisions that mattered most in real runs (84 programs, 1.06M+ endpoints):
1. Enforce program rules in code, not prompts: the policy gate automatically skipped 525 of 763 disallowed active stages across 882 evaluated runs, and ScopeGuard checks every result row.
2. Require content proof, not HTTP 200s: deterministic 24-stage recon runs with zero LLM tokens and recorded 0/60 false positives on wildcard catch-all hosts.
3. Connect isolated signals into chains: a typed Knowledge Graph (v9) + 3-layer FalkorDB GraphRAG bridges observations across subdomains and hands verified leads to dual-session Attacker/Victim testing.

It is not an autopilot and never auto-submits reports — a human promotes and reviews every finding.

BB-Huge Pro (full stack, 121 MCP tools, 423 skills, Practice Lab): https://github.com/ShulkwiSEC/bb-huge-pro
BB-Huge Public (lightweight starter edition, 350+ skills): https://github.com/ShulkwiSEC/bb-huge
Live docs & real case studies: https://shulkwisec.github.io/bb-huge-pro/

For AppSec engineers and hunters testing AI workflows: what guardrail do you wish every security agent enforced by default?
```

---

### 5. Bug Bounty & AI Security Discords (`#tools` / `#show-and-tell`)
Target servers: NahamSec, Bugcrowd, HackerOne, Intigriti, Jhaddix, OpenCode, Claude Developers, Anthropic MCP Discord.

```text
Hey everyone — I just open-sourced **BB-Huge Pro** (MIT, 100% self-hosted), a bug bounty workbench built around AI agents (OpenCode, Claude Code, Codex, Gemini CLI):

• **Policy Gate + ScopeGuard** — reads program rules before scanning (blocked 525/763 disallowed active stages across 882 runs)
• **24-stage resumable recon (0 LLM tokens)** — content-proof leads, 0/60 false positives on catch-alls
• **Knowledge Graph v9 + FalkorDB GraphRAG** — automatically infers cross-host exploit chains
• **121 MCP tools + 423 skills + Practice Lab (`gym/`)** — real hunts surfaced confirmed SQLi, Pre-Auth RCE, OAuth session fixation, and business-logic bugs

Pro repo: https://github.com/ShulkwiSEC/bb-huge-pro
Lighter edition (Web/Mobile/Binary/Source): https://github.com/ShulkwiSEC/bb-huge
Docs & case studies: https://shulkwisec.github.io/bb-huge-pro/

Would love feedback from anyone hunting with agents!
```

---

## Step 3: MCP Directories (High-Intent Organic Traffic)

Both repos already include `glama.json` (`maintainers: ["ShulkwiSEC"]`) so ownership verification works immediately.

| Directory | Submission URL | Action |
|---|---|---|
| **Glama MCP** | `https://glama.ai/mcp/servers` | Submit both `ShulkwiSEC/bb-huge-pro` and `ShulkwiSEC/bb-huge`, then click **Claim ownership** (`glama.json` is already live) |
| **MCP.so** | `https://mcp.so/submit` | Submit both repos under **Security** |
| **PulseMCP** | `https://www.pulsemcp.com/submit` | Submit both repos (auto-indexes into multiple MCP catalogs) |
| **Smithery** | `https://smithery.ai/` | Add repo listing under Security / Bug Bounty |
| **Official MCP Registry** | `https://registry.modelcontextprotocol.io/` | Publish via `mcp-publisher` CLI for downstream aggregator crawling |
| **Trendshift** | `https://trendshift.io/` | Check daily rank once launch traffic hits |

---

## Step 4: Awesome-List PR Pack (Compounding Backlinks & Stars)

Open clean, single-line PRs following each repository's `CONTRIBUTING.md` (alphabetical order in the Security / Bug Bounty / AI Agents section).

| Target Repository | Stars | Exact Markdown Line to Add |
|---|---|---|
| [`punkpeye/awesome-mcp-servers`](https://github.com/punkpeye/awesome-mcp-servers) | ~99.6k | `- [ShulkwiSEC/bb-huge-pro](https://github.com/ShulkwiSEC/bb-huge-pro) 🐍 🏠 - Self-hosted AI bug bounty workbench with 121 MCP tools, policy-gated 24-stage recon, typed Knowledge Graph v9 exploit-chain inference, and FalkorDB GraphRAG.` |
| [`djadmin/awesome-bug-bounty`](https://github.com/djadmin/awesome-bug-bounty) | ~6.0k | `- [BB-Huge Pro](https://github.com/ShulkwiSEC/bb-huge-pro) - Self-hosted open-source bug bounty workbench for AI agents with policy-gated 24-stage recon, Knowledge Graph chain inference, 121 MCP tools, and Practice Lab.` |
| [`appcypher/awesome-mcp-servers`](https://github.com/appcypher/awesome-mcp-servers) | ~5.8k | `- [bb-huge-pro](https://github.com/ShulkwiSEC/bb-huge-pro) - Self-hosted bug bounty workbench & 121-tool MCP server with policy-gated recon and FalkorDB GraphRAG.` |
| [`wong2/awesome-mcp-servers`](https://github.com/wong2/awesome-mcp-servers) | ~4.4k | `- [BB-Huge Pro](https://github.com/ShulkwiSEC/bb-huge-pro) - Self-hosted AI bug bounty workbench with 121 MCP tools, 423 security skills, and Knowledge Graph exploit-chain inference.` |
| [`scadastrangelove/awesome-ai-security-tools`](https://github.com/scadastrangelove/awesome-ai-security-tools) | ~1.8k | `- [BB-Huge Pro](https://github.com/ShulkwiSEC/bb-huge-pro) - Self-hosted AI bug bounty workbench featuring a typed Knowledge Graph (v9) with exploit-chain inference, 3-layer FalkorDB GraphRAG, policy-gated 24-stage recon, 121 MCP tools, and a Practice Lab. (MIT)` |
| [`TensorBlock/awesome-mcp-servers`](https://github.com/TensorBlock/awesome-mcp-servers) | ~1.5k | `- [BB-Huge Pro](https://github.com/ShulkwiSEC/bb-huge-pro) - Self-hosted AI bug bounty workbench and 121-tool MCP server for security researchers.` |
| [`EvanThomasLuke/Awesome-AI-Security-Skills`](https://github.com/EvanThomasLuke/Awesome-AI-Security-Skills) | ~124 | `- [bb-huge](https://github.com/ShulkwiSEC/bb-huge) & [bb-huge-pro](https://github.com/ShulkwiSEC/bb-huge-pro) - 350+ to 423 curated security skills and MCP workbenches across Web, Mobile, Binary, and Source Code auditing.` |
| [`gmh5225/awesome-ai-security`](https://github.com/gmh5225/awesome-ai-security) | ~71 | `- [BB-Huge Pro](https://github.com/ShulkwiSEC/bb-huge-pro) - Open-source self-hosted AI bug bounty workbench with policy-gated 24-stage recon, Knowledge Graph v9 exploit-chain inference, 121 MCP tools, and 423 security skills.` |
| [`BehiSecc/awesome-bugbounty-mcp`](https://github.com/BehiSecc/awesome-bugbounty-mcp) | Active | `- [BB-Huge Pro](https://github.com/ShulkwiSEC/bb-huge-pro) & [BB-Huge](https://github.com/ShulkwiSEC/bb-huge) - Self-hosted bug bounty MCP workbenches (35+ to 121 MCP tools, policy-gated recon, Knowledge Graph v9, 423 security skills).` |
| [`tamish560/awesome-mcp-security`](https://github.com/tamish560/awesome-mcp-security) | Active | `- [BB-Huge Pro](https://github.com/ShulkwiSEC/bb-huge-pro) - Self-hosted security research & bug bounty workbench with 121 MCP tools, scope/policy guardrails, and FalkorDB GraphRAG.` |
