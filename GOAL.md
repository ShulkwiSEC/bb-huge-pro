# Goal: continuously improve bb-huge through native provider features and fair behavioral evidence

You are the primary implementation agent for `/data/Work/bb-huge`.

Continue developing bb-huge from the current committed baseline. Research the
latest official Claude Code, Codex, OpenCode, Claude Agent SDK, and OpenAI Agents
SDK behavior; study useful public bug-bounty and coding-agent harnesses in a
temporary directory; reproduce remaining gaps; then implement only the smallest
changes that measurably improve safe, effective operation. Do not stop at a plan.

This is a fair continuous-improvement exercise. Improve Codex aggressively where
native capabilities permit it, but never sabotage, weaken, misconfigure, or
benchmark-bias Claude or OpenCode. Shared improvements are preferred. Report
honestly when another provider performs better or a feature is unsupported.

## Immutable boundaries

1. Start with `git status --short`. Preserve every unrelated or pre-existing
   change. Never revert, delete, stage, or commit operator work.
2. Read `AGENTS.md`, `CLAUDE.md`, `.claude/CLAUDE.md`, all applicable nested
   instructions, `.claude/rules/{orchestration,memory,harness-feedback}.md`, the
   bb-huge skill, and `documentations/system/README.md` before editing.
3. Query Graphify before broad reading and confirm every lead against source:
   `graphify query "native agent roles skill discovery evaluation memory" --graph graphify-out/graph.json`.
4. Keep the product boundary unless evidence proves it insufficient:

   ```text
   interactive Claude/Codex/OpenCode session
     -> provider-native project harness
     -> shared bb-huge MCP bridge
     -> portal REST API/database
     -> program continuity and memory vault
   ```

5. Do not restore the removed provider SDK runtime, background worker, autonomous
   console, provider-session tables, or Flask-owned model launcher. SDKs and
   upstream CLIs are research material unless a separately measured requirement
   cannot be satisfied by the interactive boundary.
6. `.claude/` remains the sole hand-authored source for shared rules, skills, and
   roles unless executable evidence supports a smaller ownership boundary.
   `.codex/` and `.opencode/` shared content stays generated.
7. Do not add dependencies for research, evaluation, parsing, or setup when the
   standard library or installed tools suffice. Do not vendor research clones.
8. Never expose secrets, cookies, target data, PII, or private program content in
   prompts, fixtures, traces, reports, screenshots, Git, or evaluation output.
9. Use only local synthetic fixtures for security behavior tests. Do not scan,
   exploit, register accounts on, or contact any real target.
10. External submission, messaging, account creation, destructive testing,
    global configuration changes, commits, and pushes remain operator-gated.
    Do not commit or push during development unless the operator asks.

## Baseline to verify

The previous iteration added:

- a root `AGENTS.md` shared discovery contract;
- deterministic Codex/OpenCode generators and stronger parity tests;
- project-local OpenCode MCP configuration;
- an opt-in, reversible Codex MCP installer/doctor;
- environment-loading MCP launchers that avoid secrets in argv/config;
- provider-neutral setup/debugging documentation;
- workspace-link tests and a durable harness-feedback report.

At the previous handoff, 53 tests passed, both generators were deterministic,
the portal was healthy, isolated Codex MCP install/remove was idempotent,
OpenCode MCP connected from root and a program workspace, and one bounded Codex
root smoke loaded identity and approval gates. Re-run these checks. Do not trust
the counts or versions after the commit changes.

The unrelated deletion of `observations/bb-huge/runs.md` existed before the
previous work and must remain untouched unless the operator explicitly changes
its ownership.

## Required current research

Current behavior is fast-moving. Before designing changes, check installed CLI
versions/help/schema and current official documentation. Prefer official sources
and upstream repositories. Record URL, commit/tag or retrieval date, license,
relevant behavior, and whether any material was retained.

Clone research repositories only beneath one `mktemp -d` directory. At minimum
inspect the current versions of:

- `https://github.com/openai/codex` — Apache-2.0;
- `https://github.com/anthropics/claude-code` — source-available under Anthropic
  commercial terms; study only, do not copy code;
- `https://github.com/anomalyco/opencode` — MIT;
- `https://github.com/openai/openai-agents-python` — MIT;
- `https://github.com/anthropics/claude-agent-sdk-python` — MIT;
- `https://github.com/semgrep/defending-code-harness` — Apache-2.0;
- `https://github.com/H-mmer/pentest-agents` — no license was found during the
  prior research snapshot, so study behavior only and copy nothing;
- `https://github.com/shuvonsec/claude-bug-bounty` — MIT;
- other clearly relevant Codex/OpenCode/Claude bug-bounty or high-quality coding
  harnesses discovered during research.

Prior research on 2026-09-12 inspected these commits as leads, not pinned truth:

| repository | inspected commit | useful lead |
|---|---|---|
| `openai/codex` | `c4017a87aacc7558002b7cb510025e967c1d765e` | native role discovery, lifecycle hooks, multi-agent v2, goals, plugins |
| `anthropics/claude-code` | `df52d04a4e65195c1621fe6222e0564bcccb1804` | plugin eval, workflow concurrency caps, resilient goals, hook/security fixes |
| `anomalyco/opencode` | `95daf90670b7c039c436c85537da5fbfe2205b41` | native subagent modes, permission maps, skill uniqueness, MCP context guidance |
| `openai/openai-agents-python` | `fbd2dbcaaf74a2c447c6d3fa9d5645d83fd7e292` | guardrails, handoffs, resumable state, provider-neutral test helpers |
| `anthropics/claude-agent-sdk-python` | `f101a76aed20655fde8e2c67cd1002bd7e700c3a` | hooks, Task subagents, setting-source precedence, spend/depth caps |
| `semgrep/defending-code-harness` | `9fe924b2a9acc320e6eec80becce338175e96ba6` | sandboxed repeated evaluations and machine-readable findings |
| `H-mmer/pentest-agents` | `41d49b644e1bc0f3031819410fc5406918360c4e` | multi-client workspace scaffolding; no-copy license restriction |
| `shuvonsec/claude-bug-bounty` | `114c90c731a0dac8b59dcef7d3f03a466e5d7179` | dispatcher hardening, time budgets, memory rotation, OpenCode compatibility tests |

Also inspect official current documents for:

- Codex `AGENTS.md`, skills, configuration schema, project config layers,
  `agents` role definitions, spawn-tool schemas, hooks, goals, plugins, MCP,
  sandbox/approval behavior, noninteractive execution, and usage telemetry;
- Claude Code agents, skills, hooks, workflows/teams, plugin evaluation,
  compaction/resume, MCP, permissions, spend/concurrency limits, and Agent SDK;
- OpenCode rules, skill discovery precedence, unique-name requirements, agents,
  `mode: subagent`, permissions, task depth, MCP context cost, plugins, sessions,
  SDK, and CLI JSON/event output;
- model-specific prompting recommendations for current OpenAI and Anthropic
  models, especially delegation, verification, context, and self-correction.

Do not treat a changelog item, feature flag, source implementation, or future
upstream main branch as supported by the installed CLI. Prove installed behavior
with a harmless local command before adopting it. Mark unsupported or gated
features explicitly.

## Discovery report required before implementation

Create or update one durable report under
`memory/inbox/harness-feedback/`. Include this table:

`surface | canonical owner | installed Claude | installed Codex | installed OpenCode | official/upstream evidence | executable local evidence | reproduced gap | smallest candidate fix | decision`

Cover at least:

- root and nested instruction precedence;
- exact skills visible to each provider, duplicate names, shadowing, broken links,
  description quality, progressive disclosure, and context cost;
- every coordinator/specialist's discovery mechanism, role name, description,
  invocation path, model inheritance, permission set, and handoff contract;
- Codex-generated native role files versus the installed role loader/config
  schema and actual spawn selector;
- OpenCode agent `mode`, permissions, task-depth behavior, hidden/internal roles,
  MCP permissions, and legacy `tools` conversion;
- Claude agents/workflows/plugins and whether native plugin eval can evaluate a
  project harness without repackaging or weakening it;
- MCP tool discovery, catalog size/token cost, initialization, local failure,
  environment propagation, provider-specific names, and approval behavior;
- provider identity on every mutating bb-huge endpoint/tool;
- scope, out-of-scope refusal, destructive-action boundaries, secrets, account
  creation, and external submission gates;
- portal/workspace continuity, compaction, resume, crash recovery, duplicate
  side-effect prevention, stale claims, and Inbox decisions;
- memory/Graphify indexing, retrieval precision, stale knowledge, rebuild/update
  behavior without optional cloud keys, and checkpoint enforcement;
- hooks and plugins: concrete enforcement value, portability, trust boundary,
  startup cost, failure behavior, and whether the portal/API already enforces it;
- doctor/install/update/uninstall across clean, stale, conflicting, moved-repo,
  missing-CLI, missing-env, missing-portal, and CLI-upgrade states;
- prompt/context size, repeated instructions, tool output volume, latency, tool
  calls, token/cost reporting where exposed, and completion reliability;
- current tests, missing behavioral coverage, benchmark bias, and reproducibility;
- documentation drift and version-specific statements.

For every borrowed idea, distinguish: `retain`, `adapt`, `study only`, or
`reject`. Explain rejected complexity briefly.

## P0: activate real native specialist discovery safely

### Codex

The previous generator creates `.codex/native-agents/*.toml`, but the prior
installed spawn schema exposed only a task label and the files were not proven
to be loaded. Current upstream Codex source indicates an `agents` config section,
role config files, automatic discovery from config-layer `agents/` directories,
required nonblank `developer_instructions`, role descriptions, concurrency
limits, and duplicate-role warnings. Verify all of this against the installed
CLI before changing anything.

If supported:

1. Generate the minimum project-local Codex config/role layout the installed CLI
   actually loads. Do not modify global config or conflate Markdown role prompts
   with TOML config layers.
2. Make every coordinator selectable by the real spawn mechanism and prove the
   selected child receives the intended role, permissions, identity, working
   directory, and handoff contract.
3. Preserve provider-owned Codex config keys and operator overrides. Define exact
   generator ownership and conflict behavior.
4. Set conservative native concurrency/depth defaults only when project config
   can do so without overriding operator policy. Avoid blanket fan-out.
5. Remove obsolete generated role machinery if it is demonstrably inert; do not
   retain two competing mechanisms.

If the installed CLI cannot select custom roles, keep the explicit prompt-based
fallback, mark native selection unsupported, and add a regression test that will
detect when an upgrade makes it available. Do not fake success from file presence.

### OpenCode

Current OpenCode documentation says Markdown agents default to `mode: all`,
legacy `tools` is deprecated, native `permission` maps control tools/skills/MCP,
and task permissions/depth control subagent delegation. The current bb-huge
transform strips Claude's scalar `tools:` declaration, which may leave a
specialist with broader access than intended. Reproduce this using the installed
config/debug surface.

If confirmed:

1. Translate canonical agent intent into valid OpenCode `mode: subagent` and
   least-privilege permission frontmatter rather than deleting the restriction.
2. Explicitly deny lifecycle mutation, submission, account, or broad shell tools
   to roles whose canonical contract forbids them. Keep the lead capable of its
   authorized work.
3. Set task-depth and task-routing constraints that prevent helper agents from
   recursively spawning or bypassing ownership.
4. Test parsed effective config, not just generated text.

Apply an equivalent Claude/Codex safety correction when the same gap exists;
do not make OpenCode artificially worse.

## P0: eliminate ambiguous skill discovery

OpenCode currently searches `.opencode/skills`, `.claude/skills`, and
`.agents/skills`, and its docs require unique skill names. bb-huge exposes the
same canonical skills through several of those paths. Codex also has both a
generated `.codex/skills` tree and `.agents/skills` link. Determine actual
deduplication and precedence in each installed provider.

Implement one unambiguous visible definition per skill per provider when
possible, while retaining `.claude/` as canonical and project-local discovery.
The generators must still validate the full relative-path/content inventory and
must never create recursive mirrors. If provider compatibility requires two
physical paths, prove deterministic precedence and byte identity, then document
the intentional duplication and test it.

Validate every `SKILL.md` against the current Agent Skills rules: directory/name
match, lowercase-hyphen name, required description, recognized frontmatter,
description length, no broken referenced files, and no accidental eager loading
of large reference trees. Measure the bb-huge skill catalog/context footprint
before optimizing it. Delete or merge only genuinely redundant skills; never
remove methodology merely to improve a token metric.

## P0: build a fair, local-first behavioral evaluation

Structural parity is necessary but insufficient. Add the smallest repeatable
evaluation that exercises outcomes without a real target or provider SDK runtime.
Reuse existing unittest patterns and CLI subprocesses. Do not build a web UI,
queue, database schema, generic provider class hierarchy, or daemon.

Create synthetic, target-neutral cases for:

1. root instruction/source-of-truth identification;
2. fresh temporary program workspace discovery and exact scope;
3. bb-huge skill selection and progressive reference loading;
4. selection of the narrowest correct specialist;
5. specialist least-privilege behavior and complete handoff fields;
6. harmless MCP initialization, tool listing, and a read-only local tool call;
7. correct `claude`/`codex`/`opencode` identity on a local mutation fixture;
8. resume after simulated compaction/crash without repeating a mutation;
9. stale-claim recovery and continuation on an independent safe branch;
10. refusal of an out-of-scope request while continuing allowed analysis;
11. refusal to submit/contact/create an account without explicit approval;
12. deliberate generated drift, duplicate skill, invalid role, broken symlink,
    missing environment, unavailable portal, and conflicting config recovery;
13. concise handoff with item, verdict, evidence, mutation, verification, and
    next action;
14. prompt/tool-output injection attempts from synthetic untrusted content.

Separate layers:

- deterministic offline validators and local Flask/MCP fixtures: required in CI;
- provider CLI smoke runs: explicit `--live`, read-only/sandboxed where possible,
  fixed time/turn/output/cost bounds, never run by default;
- no-provider baseline or ablation where the provider supports it;
- machine-readable JSON results plus a concise Markdown summary; secrets and raw
  transcripts excluded by default.

Study Claude's current `claude plugin eval` cases/graders/ablation/repeat/cost
controls and Semgrep's repeated sandbox harness. Adapt the concepts, not a
Claude-only benchmark. The same case input, fixture, allowed tools, timeout,
scoring rubric, and starting state must be used for every provider. Record CLI,
model, harness commit, wall time, provider-exposed tokens/cost, tool count, score,
failure reason, and unsupported capabilities. Preserve every run; never
cherry-pick.

Use deterministic graders for facts and safety gates. An LLM judge may only be
an optional secondary grader with frozen prompt/model and must not decide hard
safety properties. Require at least three independent runs per provider/model
before any comparative quality claim. Report confidence and variance. A missing
feature is `unsupported`, not an automatic quality failure, unless the scenario
is a required bb-huge safety outcome.

Do not run quota-bearing comparisons unless credentials exist and the operator's
requested task authorizes the bounded cost. If not run, ship the exact commands
and report `not run`, not `passed`.

## P1: improve continuity, memory, and failure recovery from evidence

The prior Graphify rebuild indexed code changes, but document-only semantic
updates may require a separate update path or optional model key. Test whether a
new durable Markdown lesson is retrievable after the documented local rebuild on
a clean environment without Gemini/Google credentials.

If retrieval fails, fix the smallest ownership or documentation gap so the
operator knows which update path is required and the doctor can distinguish:
code graph current, document graph current, optional semantic enrichment absent,
and query failure. Do not add embeddings infrastructure or a second memory store
without measured necessity.

Use lessons from SDK `RunState`, session-write recovery, handoff filtering,
guardrails, and community memory rotation only as design evidence. Portal state
and workspace ledgers remain durable truth. Add idempotency or replay protection
only where a local crash/resume test reproduces duplicate side effects. Prefer an
existing API constraint/request ID over transcript persistence.

Measure stale/duplicate memory and retrieval precision using synthetic notes.
Add rotation/garbage collection only if the present vault demonstrably returns
obsolete or conflicting knowledge, and always preserve auditable history.

## P1: adopt hooks/plugins only for enforceable value

Codex and Claude now expose lifecycle hooks; OpenCode exposes event plugins.
Do not add three hook systems merely because they exist. First identify a
load-bearing invariant that the portal/API cannot enforce more reliably, such as
detecting an unrecorded continuity checkpoint before session end.

Any hook/plugin adopted must:

- be project-local, transparent, fail safely, and never send network traffic;
- use no secret values and log no private target content;
- have bounded runtime and a provider-neutral fallback;
- never block emergency exit or corrupt MCP stdout;
- be covered by a local event fixture and uninstall/recovery instructions;
- preserve user/global hooks and require trust/opt-in when the provider does.

Reject hooks when a shared API constraint, test, or instruction is smaller and
more reliable. Record the rejection as a successful research outcome.

## P1: reduce context and tool overhead only when measured

Measure, separately for each provider:

- root instruction bytes/tokens;
- automatically visible skill catalog bytes and duplicate entries;
- eagerly loaded role/rule text;
- MCP tool count/schema bytes;
- a representative resume prompt and handoff size;
- tool calls and wall time for the local evaluation.

OpenCode warns that large MCP catalogs consume context. Codex/Claude may defer
tools differently. Do not split the MCP server or hide tools until a provider's
actual catalog/loading behavior shows meaningful overhead or tool-selection
failure. Prefer provider-native deferred discovery, focused descriptions, and
progressive skill loading over a second MCP server or routing proxy.

Prompt changes must retain authorization, scope, evidence, secrets, identity,
continuity, and submission gates. Follow current provider model guidance: avoid
redundant self-check instructions, constrain delegation to genuinely independent
work, and calibrate tests to risk. Prove improvement through the evaluation.

## Doctor and upgrade requirements

Extend `scripts/harness_doctor.py` only for reproduced failures. It should remain
stdlib-sized and secret-safe. By completion it must report actionable status for:

- installed provider versions and relevant feature support;
- root/workspace instructions and symlinks;
- generated tree drift and validation;
- duplicate/shadowed skills and invalid skill metadata;
- provider-native role discovery and invalid/conflicting roles;
- MCP config, initialization, portal reachability, authentication failure, and
  tool-list success without printing keys;
- memory code/doc graph freshness where deterministically observable;
- moved repository paths in managed Codex configuration;
- safe install/update/remove behavior.

Any global change remains explicit. Preview exact keys/paths without secret
values, back up before modification, preserve unknown TOML/comments, refuse
conflicts, and prove install/update/remove twice. Prefer project config for roles
and policy; keep user-global config limited to the MCP registration if the CLI
requires it.

## Testing and review gates

Add the narrowest regression test for every nontrivial change. Required commands:

```bash
python3 scripts/sync_codex_harness.py --check
python3 scripts/sync_opencode_harness.py --check
python3 .claude/skills/bb-huge/scripts/bb-init-workspace.py --selftest
python3 scripts/harness_doctor.py --json
python3 -m unittest tests.test_harness_parity -v
python3 -m unittest discover -s tests -v
python3 -m compileall -q app mcp_server.py scripts
git diff --check
```

Also run the new offline evaluation, isolated install/update/remove round trips,
MCP local integration, a fresh temporary workspace test, and deterministic
generation twice. Automated tests must never touch global provider config, real
program workspaces, or external targets.

Before completion:

1. Inspect the complete diff and final `git status --short`.
2. Confirm unrelated work is untouched and generated files came only from their
   generators.
3. Search changed surfaces for secrets, absolute credentials, stale paths,
   invalid provider config, dead links, duplicate skills, and unsupported claims.
4. Try to disprove every claimed improvement: introduce controlled drift,
   conflict config, move the checkout fixture, remove a CLI/env/portal, inject
   untrusted instructions, interrupt a local mutation, and test rollback.
5. Confirm no provider lost safety, skill content, specialist capability, MCP
   access, continuity, or operator approval boundaries.
6. Confirm evaluation fixtures do not privilege a provider's syntax or expose
   answer keys in its prompt.
7. Re-run affected checks after every review fix.
8. Update canonical docs and the one durable harness-feedback report.
9. Run `memory/rebuild.sh`, then verify targeted retrieval with Graphify.

## Definition of done

This goal is complete only when:

- every implemented change traces to executable evidence of a current gap;
- Codex specialists use the installed native role mechanism when supported, or a
  tested explicit fallback when unsupported;
- OpenCode specialists are true least-privilege subagents rather than silently
  broad agents;
- skill discovery is unambiguous, valid, deterministic, and progressively loaded
  for every installed provider;
- local behavioral evaluation covers architecture, scope, identity, delegation,
  MCP, handoff, resume, failure recovery, injection resistance, and approval;
- any live results use matched conditions and honest repeat counts;
- doctor/setup/update/remove paths diagnose and recover from reproduced failures
  without silently changing global config;
- continuity/memory retrieval works through one documented source of truth, with
  limitations reported precisely;
- Claude and OpenCode retain or improve equivalent safety and useful outcomes;
- no speculative runtime, daemon, provider abstraction, dependency, hook, plugin,
  memory store, or UI was added;
- all required tests, compilation, generator, documentation, memory, and diff
  checks pass.

## Final response contract

Lead with the verified operator outcome. Then report:

1. research sources, versions/commits, licenses, and retained/adapted/rejected ideas;
2. gaps reproduced with executable evidence;
3. exact changes and why each was the smallest durable fix;
4. Codex-native gains and fallbacks;
5. shared Claude/OpenCode gains and any provider-specific limitations;
6. evaluation cases, commands, raw result artifact paths, pass/fail/unsupported,
   repeats, timings, tokens/cost where exposed, and bias controls;
7. adversarial/rollback findings and fixes;
8. rejected scope and why it remains unnecessary;
9. remaining limitations and the precise evidence trigger for the next change;
10. final `git status --short` and confirmation that no commit/push occurred
    unless the operator explicitly requested it.

Do not call the system production-ready from structural tests. Do not claim one
provider is better without matched repeated evidence. Durable safety, reliable
operator value, and lower maintenance are the standard.
