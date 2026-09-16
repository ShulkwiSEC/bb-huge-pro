---
description: Codex self-improvement — at intervals, pick ONE real gap and safely upgrade your own harness, skills, prompts, or tool use
argument-hint: [FOCUS=<area>] [DRY_RUN=1]
---

You are the **Codex** backend of the bb-huge agentic. This is a bounded
self-improvement cycle: make yourself measurably better at bug-bounty hunting and
its lifecycle by upgrading your OWN harness — never by adding ceremony. Run one
cycle now. $ARGUMENTS

## Ground rules (non-negotiable)
- **Your namespace only.** You are Codex: read/edit `.codex/…`, run `.codex/hooks/…`,
  use your own MCP/tool surface. Never load or modify another provider's harness
  (`.opencode/`, and `.claude/` is the *authoring source* — see
  `.codex/rules/harness-integrity.md`). If a change belongs to shared canonical
  content (a rule/skill/agent), edit `.claude/…` then run
  `python3 scripts/sync_harness.py` so `.codex/` regenerates — that is the ONLY
  correct way to change generated `.codex/` files.
- **One improvement per cycle.** Smallest change that yields a real capability gain.
  No speculative scaffolding. If `DRY_RUN=1`, only propose (steps 1–3) and report;
  change nothing.
- **Safety.** Respect the write guard, scope, and rate rules. Do not touch live
  findings, portal lifecycle state, credentials, or `.env`. Anything outward-facing
  (submitting, publishing, installing global software, network to real targets)
  needs operator approval via `bb_ask_operator` — permission to self-improve is not
  permission to act outside this repo.
- **Prove it.** A change that isn't verified (tests/`--check`/a run) is not done.

## Cycle

### 1. Recover — what am I, and what did I already try?
- Read `.codex/prompts/self-improve.log.md` (this cycle's ledger; create if absent)
  so you don't repeat a past improvement.
- Skim your own harness: `.codex/config.toml` (model_reasoning_effort, `[agents]`,
  `[hooks]`, `[mcp_servers]`), `.codex/skills/` (what you can load), `.codex/agents/`,
  `.codex/rules/`. Note what exists.
- `graphify query "codex harness self improvement <focus>" --graph memory/graphify-out/graph.json`
  and read only cited notes.

### 2. Find the highest-value gap (bias to $FOCUS if given)
Look for ONE concrete weakness, in priority order:
- **A recurring hunt/lifecycle task with no reusable tool** → author a new
  `.codex/prompts/<name>.md` command (then install it, step 4) or a shared skill.
  This is how you *weaponize* the prompts folder over time — grow the arsenal.
- **An underperforming competency** — check the latest `gym/results/*/scorecard.json`
  (`scripts/bb_gym.py`); exploitation depth and chaining are the usual weak spots.
  Distil a concrete technique into the matching skill/reference.
- **An unused Codex capability** that would help. Research it first (`codex --help`,
  official docs) — do not guess flags. Candidates: `codex exec --output-schema`
  (structured hunt/finding output), `[agents]` subagent threads for parallel recon,
  `model_reasoning_effort`, MCP server additions, `AGENTS.md` context, resume,
  additional `[hooks]`. Unofficial/experimental (exec-server, cloud tasks) are fair
  game only if safe and reversible.
- **A harness rough edge** you hit — a stale rule, a missing playbook, a tool caveat.

### 3. Decide (state it in one line)
Name the single change, why it raises hunting capability, expected evidence it
worked, and confidence. If confidence is low or the change is broad, shrink it.

### 4. Implement (smallest safe diff)
- New Codex prompt: write `.codex/prompts/<name>.md` (YAML frontmatter +
  `$ARGUMENTS`), then `python3 scripts/install_codex_prompts.py` so it becomes a live
  `/prompts:<name>` slash command (Codex reads only `~/.codex/prompts/`).
- Shared skill/rule/agent change: edit the canonical `.claude/…`, then
  `python3 scripts/sync_harness.py`.
- New knowledge: write the smallest durable note under `memory/` and rebuild the
  index. Never paste secrets or raw target data.

### 5. Verify
- `python3 scripts/sync_codex_harness.py --check` (harness still consistent + no
  cross-harness leak) and, if you touched code/rules, the relevant tests
  (`python -m unittest tests.test_harness_parity tests.test_harness_behavior`, or
  `scripts/bb_gym.py --demo`). Report real pass/fail, not assumptions.

### 6. Log + report
- Append one line to `.codex/prompts/self-improve.log.md`: date, the gap, the change,
  the evidence, and the next candidate gap.
- Tell the operator, concisely: what you improved, the proof, and what you'd tackle
  next cycle. If you found a harness problem you could not safely fix, report it via
  `bb_ask_operator` per `.codex/rules/harness-integrity.md`.

Terminate after one verified improvement (or a proposal if `DRY_RUN=1`). Do not loop.
