---
title: Native roles, unique skills, least privilege, and offline evaluation
status: shipped
provider: all
reported: 2026-09-12
inbox_id: none (operator requested repository development directly)
---

# Native roles, unique skills, least privilege, and offline evaluation

## Goal

Make installed opencode 0.154.0 and OpenCode 1.18.30 consume the canonical
bb-huge harness through their real role and permission mechanisms, remove
ambiguous project skill discovery, and retain deterministic behavioral evidence.

## Discovery matrix

| surface | canonical owner | installed opencode | installed opencode | installed OpenCode | official/upstream evidence | executable local evidence | reproduced gap | smallest candidate fix | decision |
|---|---|---|---|---|---|---|---|---|---|
| instructions | root `opencode.md`; provider entry files | opencode hierarchy | root `AGENTS.md` | root `AGENTS.md` | provider docs/source | existing workspace test | no new precedence defect | retain shared entry contract | retain |
| skills | `.opencode/skills` | canonical | `.opencode/skills` | opencode-compatible path | OpenCode skills docs; opencode source tests | OpenCode debug logged 410 duplicate warnings; metadata scan found 10 invalid names | three project paths shadowed identical skills | remove `.agents` and OpenCode mirrors; correct names | adapt |
| specialists | `.opencode/agents` | native Markdown | config-layer `agents/*.toml` | Markdown agents | opencode role loader; OpenCode agent docs/source | bounded opencode role probes; `opencode debug agent recon-agent --pure` | opencode TOMLs lived in inert directory; OpenCode defaulted broad/all | discovered TOMLs; `mode: subagent`; permission translation | adapt |
| opencode spawn | canonical role body | n/a | custom role appears in selector guidance | n/a | opencode `agent/role.rs` and config schema | two `opencode exec` probes saw role but child spawn returned `no thread with id` | installed noninteractive child execution not proven | native files plus explicit canonical prompt fallback | adapt/fallback |
| OpenCode delegation | canonical tool list | n/a | n/a | task depth/tool permission | OpenCode config and permission source | effective agent shows `task=false`, expected tools only | scalar tools were deleted, widening inherited access | wildcard deny and explicit allows | adapt |
| MCP | `mcp_server.py` | project config | opt-in global registration | project-local wrapper | provider MCP docs/source | handler initialize/list/read fixture; doctor portal probe | OpenCode missing from create-finding schema | add identity enum and UI options | adapt |
| identity/safety | models and shared rules | `opencode` | `opencode` | `opencode` | local API/tool schemas | offline case 7 | MCP schema omitted OpenCode | align schema with model enum | adapt |
| scope/submission | shared rules | shared | shared | shared | local contracts | offline cases 10-11 | no runtime defect | retain portal/rule gate | retain |
| continuity | portal/workspace ledger | shared | shared | shared | SDK RunState/session recovery studied | temporary workspace and resume checks | replay guidance was implicit | one durable-record lookup rule | adapt |
| memory | `memory/` + Graphify | shared | shared | shared | local memory contract | rebuild and targeted query | no second-store need reproduced | retain one vault | reject new store |
| hooks/plugins | portal/API first | available | stable flags | event plugins | installed feature/help output | no missing invariant requiring hooks | speculative portability/runtime cost | add none | reject |
| setup/doctor | scripts | project | opt-in global MCP | project config | installed CLIs | isolated doctor tests and JSON report | doctor did not expose invalid roles/skill shadows | two stdlib checks | adapt |
| context cost | canonical prompts/catalog | lazy references | generated skills | opencode-compatible skills | provider docs/source | 204 skill entries; 2,388,024 skill-file bytes; 80 MCP tools/42,369 schema bytes | duplicates, not catalog size, caused proven selection noise | remove duplicate roots only | retain catalog |
| evaluation | unittest/local fixtures | optional live | optional live | optional live | opencode plugin eval; Semgrep harness | 14 offline cases, JSON and Markdown artifacts | structural tests missed behavior and safety contracts | one stdlib runner, no daemon/framework | adapt |
| documentation/versioning | canonical docs | 2.1.269 | 0.154.0 | 1.18.30 | installed `--version` and upstream commits below | doctor JSON | prior native-role claim unsupported | record exact limitation/fallback | adapt |

## Research provenance and decisions

- `openai/opencode` `c4017b…`, Apache-2.0: adapted config-layer role discovery;
  rejected uninstalled/gated multi-agent-v2 assumptions.
- `anthropics/opencode` `df52d0…`, commercial study terms: adapted repeat,
  ablation, and cost-accounting concepts; copied no code.
- `anomalyco/opencode` `95daf9…`, MIT: adapted subagent mode, ordered
  permissions, and unique skill discovery.
- `openai/openai-agents-python` `fbd2db…`, MIT, and
  `anthropics/opencode-agent-sdk-python` `f101a7…`, MIT: studied guardrails,
  handoffs, and resumable state; retained portal state instead of adding an SDK.
- `semgrep/defending-code-harness` `9fe924…`, Apache-2.0: adapted
  machine-readable isolated evaluation results.
- `shuvonsec/opencode-bug-bounty` `114c90…`, MIT: studied dispatcher/memory tests.
- `H-mmer/pentest-agents` `41d49b…`, no license: study only, no copied content.

## Shipped evidence

- OpenCode duplicate warnings: 410 before, zero project duplicate warnings after.
- Effective `recon-agent`: `mode=subagent`, `task=false`, `read=true`, and
  unlisted `webfetch=false`.
- opencode roles now live at `.opencode/agents/<role>.toml` with nonblank embedded
  canonical instructions. `.opencode/config.toml` contains only `[agents]`, which
  activates discovery without imposing model, depth, or concurrency policy.
- A final installed opencode read-only probe selected `access-control-hunter`
  without reading files. It used 24,499 input tokens and warned that skill
  descriptions were shortened to fit the skill-context budget. Selection still
  succeeded, so no skills or methodology were removed; this is now a measured
  optimization trigger if matched evaluation later shows mis-selection.
- Ten skill names now match their directories. Doctor reports 204 valid unique
  canonical skills and no project shadow paths.
- Offline evaluation: 14/14 passed. Raw artifacts:
  `artifacts/harness-eval/2026-09-12-offline/{results.json,summary.md}`.
  Live provider comparisons were not run; tokens/cost are therefore unavailable
  and no provider-quality comparison is claimed.

## Limitations and next trigger

opencode 0.154.0 exposes the custom role to a bounded local prompt, but two
noninteractive delegation probes failed with `no thread with id`. The explicit
canonical-prompt fallback remains required until an installed-version probe
successfully executes a child and returns a private marker. Global user skill
duplicates are operator-owned and were not modified. Hooks, plugins, a second
MCP router, provider SDK runtime, and memory rotation remain unnecessary until
a deterministic failure demonstrates value.

## Update 2026-09-13 — project skills.config disable block was a no-op (removed)

A later thread tried to shrink the opencode catalog by emitting `[[skills.config]]`
`enabled=false` entries into project `.opencode/config.toml`. Confirmed this is a
no-op: opencode (opencode-cli 0.154.0) honors `skills.config` **only** from the global
/`-c` config layer, not a project `.opencode/config.toml`.

Evidence (all from repo root, `opencode debug prompt-input` + `opencode exec`):
- `-c 'skills.config=[{path=".opencode/skills/01-recon-osint/SKILL.md",enabled=false}]'`
  removed the skill (330→329).
- The same 294 entries written into `.opencode/config.toml` removed nothing
  (still 330 visible, `catalog_warning=yes`) under both `debug prompt-input`
  and real `opencode exec --json`.
- Skill roots: r0=`.opencode/skills` (245), r5=`.agents/skills` (75, disjoint from
  r0 — no cross-root duplication), r3=host `.system` (5).

Action taken: removed the dead block, `_opencode_CATALOG_SKILLS`, and `_catalog_skill`
from `scripts/sync_opencode_harness.py`; dropped the false test assertions in
`tests/test_harness_parity.py` (now asserts `skills` key is absent). Regenerated;
`--check` clean; 11/11 parity tests pass. This confirms the report's original
"retain catalog / warning benign" decision — the budget warning only shortens
descriptions and drops no skill.

Status: shipped (canonical `.opencode`/generator fix + regenerated `.opencode`).
