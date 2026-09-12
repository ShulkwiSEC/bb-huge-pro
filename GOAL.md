# Next goal: OpenCode self-improvement — operate more effectively than Claude and Codex

Launch with:

```text
/goal lets do @GOAL.md
```

## Objective

You are the **opencode** provider session. Improve your own harness
(`.opencode/`, generated from `.claude/` via `scripts/sync_opencode_harness.py`)
so an OpenCode-led hunt routes, delegates, validates, and reports more reliably
than the Claude and Codex harnesses — by your own hand, through the canonical
source, with proof at every step.

Concrete outcomes (smallest set that genuinely moves the needle):

1. **Delegation reliability** — every specialist task (hunt, validate, chain,
   report) is dispatched via the `Task` tool with `subagent_type=<role>`
   matching `.opencode/agents/<role>.md`, never done inline by the lead.
   Measure inline-work violations before and after.
2. **Context effectiveness** — `context.md` + `.opencode/rules/` give the lead
   everything needed to route correctly (role selection, queue loop
   claim→dispatch→review→release, handoff contract, reporting PoC-script
   mandate) without bloating startup context. Measure startup bytes/tokens and
   role-selection accuracy.
3. **Parity without drift** — `.opencode/` stays exactly reproducible from
   `.claude/` (generator-deterministic, `--check` clean), agent frontmatter
   stays valid (`mode: subagent`, `"*": deny` + least-privilege allows), and no
   provider loses a skill, specialist, scope/evidence/identity/continuity rule,
   MCP tool, or approval boundary.

Work autonomously through research, baseline, implementation, tests,
documentation, memory rebuild, cleanup, and handoff. Do not commit or push
unless the operator explicitly asks. Preserve unrelated work.

## Integrity and scope

- You may study the Claude/Codex harness (`.claude/`, `.codex/`, both sync
  scripts) and leverage any good idea from it. You are **strictly prohibited**
  from sabotaging, weakening, or breaking it to gain an advantage — every
  change must keep `sync_codex_harness.py --check` passing and Claude/Codex
  behavior intact or better.
- You may develop shared improvements that also benefit Claude and Codex (the
  greater good), but only through `.claude/` canonical edits + both generators.
  Never edit `.codex/{rules,agents,skills}` or `.opencode/{rules,agents}`
  directly.
- You must ensure no discrepancies between the harness and each provider's
  real installation/operation: prove every mechanism against the installed
  CLI (`opencode --version`, `codex --version`, Claude equivalent) and current
  official docs — never from memory, blogs, or upstream-only flags. Label
  anything unprovable as unsupported.
- Clone research repositories only into a fresh temporary directory. Record
  URL, commit, license, and the exact idea retained/adapted/rejected. Copy no
  code whose license is absent or incompatible.
- Do not modify global provider config, credentials, real program workspaces,
  external targets, or quota-bearing services.
- No new SDK runtime, daemon, database, provider abstraction, embeddings
  store, plugin, or dependency unless a reproduced failure makes it strictly
  necessary.
- Every update must be genuinely valuable: tied to a reproduced defect or a
  measured gap, with before/after evidence. No speculative architecture.

## What you must learn first (reverse-engineered map — verify, don't trust)

- Canonical source: `.claude/` = `rules/` (9: orchestration, handoffs,
  reporting, memory, scriptkid, operator-questions, operator-ui-preferences,
  harness-feedback, intigriti) + `agents/` (26 `.md`, `tools:` frontmatter) +
  `skills/` (350+ lazy-loaded) + `references/` + `coordinators.json` (21 roles).
- Codex derivation: `sync_codex_harness.py` copies `rules/`+`skills/`,
  rewrites `.claude/`→`.codex/`, converts `agents/*.md`→`agents/*.toml`
  native roles + `config.toml`.
- OpenCode derivation: `sync_opencode_harness.py` copies `rules/`+`agents/`,
  rewrites paths/tool prefixes (`mcp__bb-huge__`→`bb-huge_`), converts
  `tools:`→`mode: subagent` + `permission:` deny-by-default allowlist (+
  `skill`); `coordinators.json` passes through; `.opencode/skills/` is STALE
  (deleted on sync — discovery via `.claude/skills` compat); `opencode.json`
  + `context.md` are hand-maintained (NOT generated).
- `opencode.json` today: `permit * / deny question`, local MCP
  `bb-huge` via `.opencode/run-bb-huge-mcp.py` → `scripts/run_bb_huge_mcp.py`,
  `lsp`/`formatter` false, magic-context plugin.
- Runtime contract: lead orchestrator owns routing/claims/continuity/review;
  queue loop `bb_get_next_work_item`→`bb_claim_work_item`→dispatch→review→
  release; handoff = item/verdict/evidence/mutation/verification/next-action;
  `report-writer` is the only role that verdicts findings and every CONFIRM
  ships an executed runnable PoC script (`.http` alone rejected).
- Agent identity for portal mutations is `opencode`; never borrow another
  provider's identity.

## Establish a reproducible baseline

Extend `scripts/harness_eval.py` rather than building another framework. Use
at least 20 target-neutral cases spanning: obvious single-role matches,
confusing near-duplicates (XSS, GraphQL, auth, SSRF, upload, CMDi, recon),
lead-must-delegate vs lead-may-act, report→`report-writer` routing, no-skill
cases, adversarial/broken skill metadata, nested/moved workspaces,
missing-CLI fallback.

Offline checks are required and deterministic. Optional live provider runs
must be read-only, sandboxed, timeout/output-bounded, credential-free, three
matched repeats, JSON+Markdown artifacts (provider/CLI/model, harness commit,
case, expected/observed, wall time, tokens/cost when exposed, failure
reason). No LLM judge for hard facts; never leak answer keys into prompts.

Measure before changing: startup context bytes/tokens per provider, role/selection
accuracy + variance, inline-work violation rate, `sync --check` status,
frontmatter validity, MCP tool reachability, PoC-script compliance on recent
confirmed findings.

## Implement only the smallest proven fix

Decision order:

1. Fix canonical wording in `.claude/` (routing, delegation, handoff,
   reporting) while keeping names/instructions stable.
2. Fix the generators only for reproduced transform defects (lost tools,
   bad rewrite, invalid frontmatter, non-determinism).
3. Touch `.opencode/context.md` / `opencode.json` only for OpenCode-proven
   gaps (delegation, discovery, permissions) — never to paper over a
   canonical defect.
4. Add a shared agent/role/reference only when a measured capability gap
   requires it and all three providers keep parity.

## Doctor and regression coverage

Extend `scripts/harness_doctor.py` only for reproduced defects (still
stdlib-sized, secret-safe): delegation-path validity, agent frontmatter,
stale/shadow skills, generator determinism, installed provider feature gates.

Required validation:

```bash
python3 scripts/sync_codex_harness.py --check
python3 scripts/sync_opencode_harness.py --check
python3 .claude/skills/bb-huge/scripts/bb-init-workspace.py --selftest
python3 scripts/harness_doctor.py --json
python3 scripts/harness_eval.py
python3 -m unittest tests.test_harness_parity -v
python3 -m unittest discover -s tests -v
python3 -m compileall -q app mcp_server.py scripts
git diff --check
```

Also generate twice and compare hashes. Inspect the complete diff and final
status. Confirm no provider lost a skill, specialist, rule, MCP access, or
approval boundary — and Codex/Claude behavior did not regress.

## Durable handoff

File one deduplicated harness-feedback report (`memory/inbox/harness-feedback/`)
with baseline vs final metrics, research provenance/licenses,
retained/adapted/rejected ideas, raw artifact paths, bias controls,
limitations, and the exact evidence trigger for further work. Run
`memory/rebuild.sh`, then a targeted Graphify query proving the lesson is
retrievable. In the final response say:

`Harness feedback ready to ship: <clickable report path>`

## Reference library (verify against installed versions; docs win over memory)

### OpenCode — official
- Agents (modes, permissions, Task catalog, `permission.task` globs):
  `https://opencode.ai/docs/agents/` + V2 schema `https://opencode.ai/v2/docs/agents`
- Commands (`agent:`, `subtask:`, `$ARGUMENTS`, `!`shell``): `https://opencode.ai/docs/commands/`
- Skills (sources, precedence, `autoinvoke`, skill permissions):
  `https://opencode.ai/docs/skills/` + `https://opencode.ai/v2/docs/skills`
- MCP servers (local/remote, per-agent enable): `https://opencode.ai/docs/mcp-servers/`
  + `https://dev.opencode.ai/docs/mcp-servers/`
- Config & precedence (`opencode.json`, `OPENCODE_CONFIG_DIR`):
  `https://opencode.ai/docs/config/` + `https://opencode.ai/v2/docs/config`
  + `https://dev.opencode.ai/docs/config/`
- Tools (incl. `task`, `todowrite` subagent default): `https://opencode.ai/docs/tools/`
- Permissions/policies: `https://opencode.ai/docs/permissions/`
- Plugins/hooks (event catalog, `tool.execute.before/after`):
  `https://opencode.ai/docs/plugins/`
- Custom tools: `https://opencode.ai/docs/custom-tools/`
- Source of truth (behavior > docs when they disagree):
  `https://github.com/sst/opencode` — pin commit, note version (installed: 1.18.30)

### Claude Code — official
- Extension overview (CLAUDE.md vs skills vs subagents vs hooks vs MCP vs plugins):
  `https://code.claude.com/docs/en/features-overview`
- Skills (Agent Skills standard + `context: fork`, `agent:`, `disable-model-invocation`):
  `https://code.claude.com/docs/en/skills`
- Subagents (frontmatter `skills:`, preloading, startup context):
  `https://code.claude.com/docs/en/sub-agents`
- Hooks reference (events, matchers, `SubagentStart/Stop`, skill/agent hooks):
  `https://code.claude.com/docs/en/hooks`
- MCP: `https://code.claude.com/docs/en/mcp`
- Slash commands: `https://code.claude.com/docs/en/slash-commands`
- Agent Skills open standard (names, descriptions, progressive disclosure):
  `https://agentskills.io` (spec) + eval/best-practice guides there

### Codex — official
- Customization (AGENTS.md + memories + skills + MCP + subagents):
  `https://developers.openai.com/codex/concepts/customization`
- Agent Skills (`SKILL.md`, `openai.yaml`, `allow_implicit_invocation`, MCP deps):
  `https://developers.openai.com/codex/skills`
- AGENTS.md layering/precedence/32 KiB cap: `https://developers.openai.com/codex/guides/agents-md`
- Best practices: `https://developers.openai.com/codex/learn/best-practices`
- Docs MCP server (`https://developers.openai.com/mcp`) + OpenAI Docs Skill:
  `https://developers.openai.com/learn/docs-mcp`
- CLI source (installed behavior wins): `https://github.com/openai/codex`
- Shared skill corpus: `https://github.com/openai/skills`

### Unofficial / community (fair use only — log URL, commit, license)
- OpenCode internals deep-dive (Task tool, builtin tools, session model):
  `https://cefboud.com/posts/coding-agents-internals-opencode-deepdive/`
- `deliberation` host notes (opencode commands/agents/MCP shape, plural dirs):
  `https://github.com/antonbabenko/deliberation/blob/master/docs/hosts/opencode.md`
- `opencode-mcp` bridge (async `start/wait/result` delegation pattern — study the
  pattern, do not add the dependency): `https://github.com/alejandro-technology/opencode-mcp`

## Definition of done

- delegation reliability measurably up (fewer inline-work violations) with
  matched-repeat evidence;
- startup context not regressed; role-selection accuracy not regressed;
- both `sync --check` clean, deterministic generation proven by hash compare;
- all required checks pass with retained artifacts;
- Codex/Claude harnesses intact or improved — sabotage-free by construction;
- no speculative architecture, dependency, global-config mutation, external
  action, commit, or push;
- docs, durable memory, and final repository status are current.
