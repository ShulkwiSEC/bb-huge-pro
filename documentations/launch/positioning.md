# bb-huge positioning

Method: April Dunford, *Obviously Awesome*. Positioning is the context that makes bb-huge's value obvious: what it
is compared with, which strengths get noticed, and who it is for. Messaging (README, launch posts) is derived from
this page, never the other way round.

**Status: draft v1.** Built from the code, the docs and the maintainer's own hunting. There have been no customer
interviews yet. Lines marked **⚠ validate** are hypotheses to test with 15–20 real users before the public launch.

## Score

| | Score | Why |
|---|---|---|
| Before this pass | **2 / 10** | The README was 15 lines. It never said what bb-huge is, who it is for, or why it is different. |
| Now | **7 / 10** | All five components are defined and the README, wiki and launch kit say the same thing. |
| To reach 10 | | 15–20 interviews with happy users (Step 1), real proof points (see below), and a second person independently writing the canvas and getting the same answers. |

## The canvas

| Component | bb-huge |
|---|---|
| **Competitive alternatives** | (1) A terminal, shell scripts and a notes app. (2) Recon frameworks that run tool chains. (3) A general AI coding agent with a prompt. (4) Closed, hosted autonomous-pentest products. (5) Platform dashboards that only track reports. |
| **Unique attributes** | Program rules are parsed and enforced: active tools are skipped unless the policy explicitly allows scanning, and every result row is scope-checked. A checkpointed recon engine that resumes after a crash and detects drift. One portal and 100+ MCP tools, so every agent works on the same programs, identities, evidence and claims. A memory vault and knowledge graph that outlive a chat session. Pre-submission evaluation and platform-specific report formatting. An orchestrator that never hunts. Pipeline output is leads, never findings: nothing is promoted without a human. |
| **Value themes** | **Stay in scope, by construction.** **Never lose a hunt.** **Reports that survive triage.** |
| **Best-fit customers** | Solo and small-team bug bounty hunters who already use an AI coding agent (OpenCode, Claude Code, Codex) and run three or more programs at once, comfortable self-hosting a Python app. |
| **Market category** | **Bug bounty workbench**, a subcategory of hunting tools: "the open-source workbench for AI-assisted bug bounty hunting". |
| **Relevant trends** | AI agents are now a normal part of a hunter's toolkit. MCP is becoming the standard way agents reach tools. Programs are pushing back on unscoped automation and low-quality, AI-written reports. **⚠ validate** how strongly hunters feel each of these. |
| **Positioning statement** | *For bug bounty hunters who work with AI agents across several programs, bb-huge is the open-source hunting workbench that keeps every agent inside the rules, remembers every hunt, and turns recon into evidence-backed reports.* |
| **Key proof points** | See "Proof" below. |
| **Narrative** | See "Launch narrative" below. |
| **Messaging** | Headline: **"Hunt with AI. Stay in scope. Keep every lead."** |

## Step 1: competitive alternatives

What a hunter does today if bb-huge did not exist. **⚠ validate** each cluster with interviews.

| Alternative | What the hunter gets | What is left to the hunter |
|---|---|---|
| Terminal, scripts, notes app | Total control, no setup | Re-reading old notes, re-running recon by hand, no record of which program allows which scan |
| Recon frameworks | Many tools run at scale | Reading program rules, deciding what is allowed, tying output to an agent or a report |
| General AI agent + prompt | Fast, flexible reasoning | Scope safety, durable memory, shared state between agents, evidence discipline |
| Closed autonomous-pentest products | Hands-off testing | Aimed at security teams, hosted, not the hunter's own workflow or data |
| Platform dashboards | Submit and track reports | Everything before the report |

"Doing nothing different" is the biggest competitor: most hunters assemble their own setup, and switching costs time.

## Step 2: unique attributes

Each one is true in the code today. The **combination** is the differentiator. Individually, others may have one or two
of them, so the launch copy never says "only" about a single attribute. **⚠ validate** the competitor landscape
before launch and do not claim "first" or "only" without checking.

| Attribute | Where it lives |
|---|---|
| Program policy gate: no explicit scanning permission means active tools are skipped; a stated rate limit is obeyed | `scripts/tool_policy.py`, `app/pipelines/checkpoint/policy.py` |
| Scope guard on every row of every stage, including out-of-scope exclusions | `ScopeGuard` in `app/pipelines/checkpoint/state.py` |
| Resumable recon engine: atomic state, commit protocol, drift detection, executor lease | `app/pipelines/checkpoint/` |
| 24 recon stages, deterministic, zero AI tokens | `app/pipelines/recon/` |
| Portal plus 100+ MCP tools shared by every agent | `mcp_server.py`, `app/routes/api.py` |
| Specialist agent roster plus an orchestrator that never hunts; portal claims so no two agents duplicate work | `.opencode/`, `documentations/referee.md` |
| 400+ skills routed by task, loaded on demand | `.opencode/skills/` |
| Memory vault plus knowledge graph | `memory/` |
| Identity subsystem for multi-account testing | `documentations/identity-subsystem/` |
| Pre-submission evaluation and platform-specific reports (HackerOne, Bugcrowd, Intigriti, YesWeHack, Inspectiv, Bugbounty.sa) | `app/services/vuln_eval.py`, `mcp_servers/` |
| Training gym with a seeded vulnerable range | `gym/` |
| Leads, not findings: pipeline rows carry evidence and a next step, and a human promotes them | `app/services/pipeline_findings.py` |

## Step 3: attributes to value

| Attribute | So what? | Value |
|---|---|---|
| Policy gate + scope guard | The agent cannot scan what the program forbids or touch a host that is out of scope | **No banned programs, no out-of-scope reports, no awkward emails from triage** |
| Checkpointed engine + portal state + memory | A crash, a closed laptop or a new chat loses nothing | **Pick up any hunt where you left off, days later** |
| Evidence rules + pre-submission evaluation + platform formatting | A report arrives with proof, the right fields and a duplicate check | **Fewer N/A and duplicate closures, more triaged reports** |

## Step 4: best-fit customers

**Look like:** solo or two-to-five-person hunting teams; already pay for or run an AI coding agent; juggle 3+ programs;
use HackerOne, Bugcrowd, Intigriti, YesWeHack, Inspectiv or Bugbounty.sa; comfortable with Python, a terminal and
self-hosting; care about program rules because their account standing matters.

**Do not look like (negative criteria):** wants a hosted click-to-hack service; wants fully unattended
submission of reports; wants to test targets without authorization (bb-huge is built to refuse that); has never used
a bug bounty platform. These are not insults, just a different tool.

## Step 5: market category

| Option | Verdict |
|---|---|
| Head-to-head: "recon framework" | Crowded with mature, popular tools, and it hides what is new (agents, rules, memory). Rejected. |
| New category: "AI hacker" / "autonomous pentester" | Invites comparison with closed products, sets expectations of full autonomy, and raises authorization worries. Rejected. |
| **Subcategory: "bug bounty workbench"** | Prospects get it in 30 seconds ("a place where I do my hunting"), and the modifiers ("for AI agents", "open-source", "policy-aware") carry the differentiation. **Chosen.** |

## Proof

**True today and safe to state:** 24 recon stages; 100+ MCP tools; 400+ skills; six bounty platforms; a test suite of 50+
files; MIT licence; self-hosted, so data stays on the user's machine; a seeded training range for evaluating agents.

**Needs real data before the launch (do not invent):**
- Bounties or accepted reports found using bb-huge (with the hunter's permission).
- Three short testimonials from hunters who run it, ideally with a before/after ("2 hours of setup per program → 10 minutes").
- A benchmark from the gym: score per provider, published with the method.
- A 60-second screen recording of one real hunt (add to the README and the first post).

## Launch narrative

1. **Problem.** AI agents made hunting faster, and made it easier to go out of scope, lose context between sessions
   and submit reports that look right and are wrong.
2. **Old way.** A pile of scripts, a notes app, and a prompt you rewrite every day.
3. **New way.** Treat hunting like an operation: rules enforced by code, state that survives, evidence before words.
4. **bb-huge.** A self-hosted workbench: the recon engine, the portal, the agents and the memory in one place.
5. **Proof.** Show one real hunt end to end, then the numbers above.

## What bb-huge is not

Say this early; it builds trust faster than any feature.

- Not an autopilot that submits reports. A human reviews everything.
- Not a scanner that ignores program rules. When rules are unclear, it asks or skips.
- Not a hosted service. It runs on your machine.
- Not a replacement for knowing how to hunt. It removes the busywork around the hunting.

## Open questions for the interviews

1. What did you use before? What did you stop using, and why?
2. What is the worst thing an agent did to you on a program (out of scope, rate-limited, banned)?
3. What do you lose between two hunting sessions?
4. Which of our three value themes would you pay for first? Which do you not care about?
5. What made you hesitate to self-host it?
