# Launch kit

Everything needed to take bb-huge from a private repo to a public launch. The wording comes from
[positioning.md](positioning.md). **Do not publish a number, quote or result here until it is real.** Every figure in the
draft posts below is either true today (see "Proof" in the positioning doc) or marked `[fill in]`.

## 0. Pre-flight: blockers before the repository goes public

Work through this list in order. Items 1–3 are one-way doors: once a repo is public, anything in its history is
copied within minutes and cannot be taken back.

- [ ] **0. A live-looking token is in the tree right now.** `.opencode/opencode.json` has a `BUGBOUNTY_SA_TOKEN` value
      (48 random characters) in its `env` block, tracked since 2026-11-22 and pushed to `main`. Rotate it on bugbounty.sa
      first, then move the new value to `.env` and reference it from the config instead of inlining it. The weekly secret
      scan in `.github/workflows/security.yml` is deliberately not allowlisted for this file, so it stays red until the
      line is fixed.
- [ ] **0b. A real program is shown or named in four places.** `assets/images/target-leads.png` (the README hero) is a
      capture of a real public program with real hostnames, your browser chrome and a sidebar listing other programs
      you hunt. `documentations/system/22-hunt-retro-*.md` is a retro of a real hunt, and three other system docs
      name the same program. The public site already excludes them (`site/blocklist.txt`); the repository itself
      does not. Replace the README image with `assets/images/target-leads.jpg` (demo data), and rename or remove the retro.
- [ ] **1. Secrets in history.** A scan of the full history (`gitleaks git --redact`) found about 2,400 hits. Almost all are
      example keys in docs and public reports, but **one `github-pat` hit sits in `main`'s history** (a committed Codex
      session file, Oct 2026), and agent session files were committed in the past (`.codex/sessions/`, `.omc/state/`,
      `codex-session-*.md`; all removed from the tree since). Do this: **revoke every token you used around then**, then
      decide between purging history (`git filter-repo --path .codex --path .omc --path-glob 'codex-session-*' --invert-paths`,
      then force-push; every clone must re-clone) or publishing a fresh repository with squashed history.
- [ ] **2. Third-party content.** See [NOTICE.md](../../NOTICE.md). `memory/kb/howtohunt` is GPL-3.0 inside an MIT repo,
      two more corpora have no license, and `memory/raw` holds about 10,000 copied disclosed reports. Replace them with a
      fetch script (the manifest already has source URL and commit) or get permission.
- [ ] **3. Git LFS and bandwidth.** `*.png` and `*.mp4` are tracked in LFS. On GitHub's free LFS quota, viral traffic can
      make **every `git clone` fail** with a bandwidth error. Move README assets off LFS (JPEG/WebP, which the README
      already uses) and stop tracking videos in LFS (`git lfs migrate export`); the demo videos are hosted as GitHub
      attachments already.
- [ ] **4. Tone of the agent prompt.** `.opencode/AGENTS.md` opens with "Unstopable BlackHat Hacker". That reads badly to
      program owners and platforms, and it contradicts "authorized testing only". Rewrite the persona's framing (the
      behavior rules can stay) before strangers read it.
- [ ] **5. Name.** The repository is `bb-huge-pro`; the product is `bb-huge`. Pick one. Search for the name on GitHub and
      the package indexes first. Update the clone URL in the README, `.github/ISSUE_TEMPLATE/config.yml` and CONTRIBUTING.
- [ ] **6. Fresh-clone test.** On a clean machine: clone, `./setup.sh`, `python run.py`, add a program, run a pipeline.
      Fix whatever breaks. The first hour of strangers' experience is your launch.
- [ ] **7. GitHub settings.** Discussions is on, with the default categories (Announcements, General, Ideas, Polls, Q&A,
      Show and tell). Turn on private vulnerability reporting, secret scanning and push protection once the repository is
      public. Upload `assets/images/social-preview.jpg` (Settings → Social preview, 1280×640). To publish the site, set the
      repository variable `PAGES_ENABLED=true`: **a Pages site is public even when the repository is private**, so do it on
      launch day, not before. Create the first wiki page so the wiki can be published
      (`scripts/publish_wiki.sh`).
- [ ] **8. Proof.** Record the 60-second demo (section 6). Collect 2–3 real quotes. Publish one real result (with permission).
- [ ] **9. Seed the issues.** Open 8–10 `good first issue` items (section 8) so the first visitors have somewhere to start.

## 1. Headline options

Pick one and use it everywhere. Test the top two with five hunters before launch.

| | Line | Why |
|---|---|---|
| **A** | **Hunt with AI. Stay in scope. Keep every lead.** | Three promises that map to the three value themes. Recommended. |
| B | The open-source workbench for AI bug bounty agents. | Says the category plainly. Good as the subtitle. |
| C | Your AI hunter, with a leash that holds. | Memorable, a little cute. Good for social. |

## 2. Pitch at three lengths

**One line.** bb-huge is an open-source workbench that keeps AI bug bounty agents inside the program's rules and
remembers every hunt.

**30 seconds.** AI agents made hunting faster, and made it easy to go out of scope, lose context between sessions and
send reports that look right and are wrong. bb-huge is the part around the agent. It reads the program's policy before it
scans, checks every result against scope, resumes recon after a crash, keeps one shared memory of programs, evidence and
accounts, and makes the agent prove a claim before it writes it. It is self-hosted and open source, and it speaks MCP, so
it works with the agent you already use.

**Two minutes.** Add the 30 seconds, then the proof: 24 recon stages, 11 of them policy-gated, a portal with 100+ MCP tools,
agents that coordinate through claims instead of stepping on each other, and a training range that scores how well your
agents really find bugs. Then the honest part: it is not an autopilot, it does not submit anything without you, and it
does not scan what the rules forbid. It removes the busywork around hunting so your time goes to the bugs.

## 3. Show HN

**Title (80 characters max):** `Show HN: bb-huge – an open-source workbench that keeps AI bug bounty agents in scope`

**First comment (post it yourself, right after submitting):**

> Hi HN, I built bb-huge because every AI hunting setup I tried failed in the same three ways: the agent drifted out of
> scope, it forgot everything between sessions, and it wrote confident reports with no proof behind them.
>
> It is a self-hosted portal plus an MCP server, so any MCP-capable agent (OpenCode, Claude Code, Codex) works on the same
> programs, evidence and accounts. The part I care most about is the recon engine: 24 deterministic stages with no AI in the
> loop, resumable after a crash, and it reads the program's policy first. Active tools (port scans, fuzzing, nuclei,
> XSS probes) are skipped unless the policy explicitly allows them, a stated rate limit is obeyed, and every result row is
> scope-checked. A hit needs content proof (a real OpenAPI document, a real `.git/HEAD`), not just a 200.
>
> The output is "leads", not findings: each one shows the evidence and the usual next step, and a human promotes it.
>
> Honest limits: it is for authorized testing only, it is early, setup takes a few minutes, and [fill in anything else
> you know is rough]. I would love feedback from people who hunt for real, especially on the policy gate: which rules do
> programs write that I do not parse yet?
>
> Repo: [link]. Demo (60 s): [link].

Notes: post Tuesday–Thursday morning US Eastern. Stay on the thread for the first three hours and answer everything,
including the hard questions. Do not ask friends to upvote; it is detected and penalized.

## 4. Reddit

- **r/bugbounty:** a short post with the 60-second demo and the three promises. Read the sidebar rules first. Ask a real
  question ("what do programs say about automation that your tools mishandle?").
- **r/netsec:** link-only technical content is expected. Submit a **write-up**, not the repo. Best candidate: "How we
  make recon resumable and policy-aware" (section 7). Self-promotion rules are strict there.
- **r/LocalLLaMA / r/ClaudeAI / r/opencode** (where they allow it): the MCP and agent-orchestration angle.

## 5. X / LinkedIn

**X thread (8 posts):**

1. AI agents made bug bounty hunting faster. They also made it easier to go out of scope, lose context and ship reports
   with no proof. I built the part around the agent: **bb-huge**, open source. 🧵 [demo clip]
2. Problem 1: scope. bb-huge reads the program's policy before it scans. No explicit permission, no active tool. A stated
   rate limit caps every tool. Every result row is scope-checked.
3. Problem 2: memory. Recon is a 24-stage checkpointed pipeline. Close the laptop mid-scan and it resumes where it
   stopped. Programs, evidence and accounts live in one portal. Lessons live in a memory vault.
4. Problem 3: slop. A detection needs content proof: a real OpenAPI doc, a real `.git/HEAD`, magic bytes. Output is
   **leads** with the evidence and the next step. Nothing becomes a finding until you say so. [screenshot of leads]
5. It speaks MCP: 100+ tools, so the agent you already use works on the same state. Agents coordinate through claims, not
   chaos.
6. What it is not: an autopilot, a hosted service, or a scanner that ignores rules.
7. Self-hosted, MIT. Setup is `./setup.sh`. [repo link]
8. I want feedback from people who hunt for real. What do programs write about automation that your tools get wrong?

**LinkedIn (one post, no thread):** lead with the problem in one paragraph, three bullets for the three promises, one
sentence on honesty ("not an autopilot"), the link, and one question for the comments.

## 6. Demo script (60 seconds, no voice-over needed, captions on)

| Time | Show | Caption |
|---|---|---|
| 0–5 s | Add a program; paste its policy | "Program rules in." |
| 5–15 s | Start the pipeline; stages tick by; one gated stage shows *skipped by program policy* | "Rules are enforced, not hoped for." |
| 15–25 s | Kill the process mid-run; restart; it resumes | "Crash? It picks up." |
| 25–40 s | Target tab: hosts ranked; open one; a lead card with evidence and next step | "Leads, with proof." |
| 40–50 s | Agent in the terminal uses the MCP tools on the same program | "Your agent, same state." |
| 50–60 s | Repo URL and the line: "Hunt with AI. Stay in scope. Keep every lead." | |

Use only reserved or owned domains. Record at 1440×900. Export a short GIF/WebP for the README (not PNG) and keep the
long version as a GitHub attachment.

## 7. Content that earns trust (one a week after launch)

1. **How we make agents obey program rules** (the policy gate): the rule parsing, the false positives, the fail-closed choice.
2. **Resumable recon in 200 lines**: the commit protocol, drift detection, the executor lease.
3. **An orchestrator that never hunts**: the referee pattern ([referee.md](../referee.md)).
4. **Leads, not findings**: why the pipeline never writes a finding.
5. **What 400 skills taught us about routing**: loading the right skill at the right time.
6. **Gym results**: how well do agents find seeded bugs, with the method published.
7. **A hunt retro**: what worked, what did not. Only for a program that allows public write-ups, and only with its permission.

## 8. Good first issues to seed (open these before launch)

Each should link to the right file and say how to test it.

1. Add a `kiterunner` API-route stage (see CONTRIBUTING: "Add a recon stage").
2. Add `dnsReaper` as a second source in `takeover_scan`.
3. Add an `interactsh` out-of-band stage for blind SSRF and XXE (gated).
4. Add `uro`-style URL dedup as an option in `historical_urls`.
5. Add a HackenProof platform adapter ([runbook](../system/17-adding-a-platform.md)).
6. Make tests independent of `.env` (a `conftest.py` that pins `BB_HUGE_IGNORE_PROGRAM_POLICY=false`).
7. Add a `docker compose` file for the portal.
8. Parse more policy phrasings in `scripts/tool_policy.py` (collect real examples in an issue).
9. Add a "promote lead → finding" button in the Leads tab.
10. Translate the README quickstart.

## 9. Launch week

| Day | Do |
|---|---|
| Mon | Final fresh-clone test. Flip the repo public in the morning. Pin the demo and the roadmap in Discussions. |
| Tue | Show HN in the morning. Stay on the thread. Post the X thread and LinkedIn after the HN post is live. |
| Wed | Reddit (r/bugbounty). Answer every issue and discussion within a few hours. |
| Thu | Post the first write-up. Thank the first contributors by name. |
| Fri | Triage: label issues, fix the top papercut, ship a patch release, write "what we learned this week". |

## 10. Community loops

- **Hunter showcase** (the "Show and tell" category): hunt cards and setups, with the program's permission. The mechanics are in [referral-campaign.md](referral-campaign.md); the announcement draft is [announcement-recon-leads.md](announcement-recon-leads.md).
- **Recon stage of the month:** a poll for the next tool to add; the winner gets a `good first issue` and a mention.
- **Contributors wall** in the README, updated each release.
- **Office hours:** one 30-minute call a month; post notes.
- **Release notes that teach:** every release explains one thing a hunter can now do.
- **Respond fast.** A first reply within a day is the strongest growth lever a small project has.

## 11. What to measure

Stars are vanity. Watch these instead, weekly:

| Signal | Why it matters |
|---|---|
| Fresh clones that reach "first pipeline run" (ask in an optional setup survey) | Activation |
| Time to first response on issues and discussions | Community health |
| Issues that are questions vs bugs vs feature ideas | Where the docs are weak |
| Repeat contributors (second PR) | Real adoption |
| Hunters who tell you what they found with it | Proof for the next post |

## 12. Questions you will be asked

| Question | Honest answer |
|---|---|
| Is this legal? | The tool is for authorized testing. It reads program rules and skips what they forbid. You are responsible for what you test. |
| Will it auto-submit reports? | No. It produces leads and drafts. A human promotes and submits. |
| Isn't this just more AI slop? | The design pushes the other way: evidence is required, detections need content proof, and pipeline output never becomes a finding by itself. |
| Does my data leave my machine? | bb-huge is self-hosted. Your agent provider sees what you send it; bb-huge does not add a cloud. |
| How is it different from ReconFTW / reNgine / Osmedeus / BBOT? | Those run tool chains well. bb-huge is built around an AI agent: shared state over MCP, per-program policy enforcement, memory and evidence rules. You can use their tools inside it. *(Check the current feature sets of each project before you post this.)* |
| Does it work with my agent? | Any MCP-capable agent. OpenCode has the deepest integration today. |
| Why so many skills and agents? | They are loaded on demand by a router, not all at once. |
