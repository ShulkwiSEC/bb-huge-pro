---
title: First-class Codex harness with fair tri-provider parity
status: implemented
provider: all
reported: 2026-09-12
inbox_id: none (operator requested GOAL.md directly)
---

# First-class Codex harness with fair tri-provider parity

## Goal
Make Codex a first-class, measurably effective bb-huge operator through correct
instruction/skill/agent discovery, reproducible MCP and workspace setup, exact
generated-harness parity, and fair provider evaluation without weakening Claude
or OpenCode.

## Impact
The generated trees currently pass narrow structural parity checks, but the
repository does not yet prove root/workspace discovery, provider-native config,
MCP setup, installation/update recovery, or behavioral effectiveness. Stale
documentation also makes a clean setup unreliable.

## Reproduction and evidence
1. Run the current harness parity suite; it checks four structural contracts and
   passes, but does not launch any provider or exercise MCP discovery.
2. Inspect the root and provider trees: `.claude/` is canonical, `.codex/` and
   `.opencode/` are generated, and `.agents/skills` links to Claude skills.
3. Inspect documentation and sync docstrings: several referenced installer,
   config-example, SDK-reference, and verbatim files do not exist.
4. Expected: a clean, idempotent, provider-native setup and executable proof of
   instruction, skill, specialist, MCP, identity, and continuity behavior.
5. Actual: generated file presence is proven; full operational behavior is not.

## Discovery evidence

| surface | canonical source | Claude behavior | Codex behavior | OpenCode behavior | evidence | gap | action |
|---|---|---|---|---|---|---|---|
| Root instructions | `CLAUDE.md`, `.claude/CLAUDE.md` | Reads Claude files | Reads `AGENTS.md` | Reads `AGENTS.md` | local trees and CLI docs | root entry absent | added short shared `AGENTS.md` |
| Program precedence | workspace managed/local files | `CLAUDE.md` + local | `AGENTS.md` then linked harness | `AGENTS.md` then linked harness | `app/workspaces.py`, initializer | parent file was Claude-labelled | corrected `programs/AGENTS.md` |
| Rules | `.claude/rules/` | canonical | rewritten copy | rewritten copy | both sync checks | OpenCode missed stale extras | exact desired/current diff |
| Skills | `.claude/skills/` | native project skills | `.agents/skills` plus `.codex/skills` | `.opencode`, `.claude`, `.agents` supported | resolved link, local CLI/config output | inventory was not asserted | exact relative inventory via generators |
| Specialists | `.claude/agents/`, registry | native definitions | generated Markdown/TOML | generated Markdown | CLI tool schema, parsed files | Codex task name is not a role selector | root dispatch contract; no fake selector |
| Provider config | provider-owned files | `.mcp.json` | user TOML | `.opencode/opencode.json` | `claude/codex/opencode mcp list` | only Claude connected initially | OpenCode project MCP; opt-in Codex installer |
| MCP environment | root `.env` | `.mcp.json` env | wrapper loads `.env` | wrapper loads `.env` | launcher source and smoke lists | unsafe copy/paste put secrets in config | no secrets in argv/config |
| Identity | mutation parameters and rules | `claude` | `codex` | `opencode` | skill/rule inspection | root contract absent | explicit provider identity in `AGENTS.md` |
| Safety defaults | provider config + shared rules | allowed-tool policy | operator sandbox/approval | project permission policy | local config/help | policies differ natively | preserved provider policies; shared gates unchanged |
| Context state | Portal + Memory + `PROGRESS.md` + bounded assembler | shared | shared | shared | workspace/skill source | no provider-specific transcript persistence | project facts remain Portal-owned |
| Memory | `memory/`, Graphify output | shared | shared | shared | rebuild/query commands | none reproduced | retained one vault |
| Setup/recovery | sync scripts, provider config | project config | no bb-huge MCP | no bb-huge MCP | initial MCP list output | no safe shared diagnostic | added doctor and exact rollback |
| Generated ownership | `.claude/` | canonical | exact generated inventory | partial generated inventory | generator source/tests | stale OpenCode files survived | deterministic pruning within owned paths |
| Documentation | README/system docs | Claude-centric | dead Codex reference | incomplete setup | missing-file search | obsolete files/workflow | replaced with executable commands |
| Evaluation | unit suite | narrow parity | narrow parity | narrow parity | original four tests | no drift/idempotence coverage | added metadata, config, drift, round-trip tests |

Codex CLI 0.154.0, Claude Code 2.1.269, and OpenCode 1.18.30 were the locally
executed versions. No retained third-party code was added.

## Proposed change
Execute the evidence-gated implementation prompt in root `GOAL.md`. Keep the
interactive provider boundary, strengthen the canonical generators and tests,
add the minimum safe setup/doctor path, correct stale documentation, and measure
behavior with local fixtures before considering larger runtime machinery.

## Acceptance checks
- [x] Root/workspace discovery contracts and provider links are structurally tested.
- [x] Skills, specialist definitions, identity, and continuity remain provider-native/shared.
- [x] Both generators detect missing, changed, extra, and top-level symlink drift.
- [x] Codex MCP install/remove is opt-in, conflict-safe, backed up, and idempotent.
- [x] Claude policy/config was not weakened; OpenCode gained project MCP discovery.
- [x] No comparative quality claim is made without three equivalent live runs.
- [x] Repository validation and retrieval checks are recorded below.
- [x] A non-interactive provider exercised every webhook MCP tool against a real callback.

## Progress
- 2026-09-12: Repository and history reversed; implementation-ready goal written
  to `GOAL.md`. Next: launch Codex with that goal and execute the discovery phase.
- 2026-09-12: Added provider-neutral discovery, exact OpenCode generation,
  safe MCP launch/setup/diagnostics, regression coverage, and executable docs.
- 2026-09-12: Added generated Codex project discovery for the shared bb-huge
  launcher and a provider-neutral `agent-acceptance-test` skill. A Codex live
  run found the non-interactive approval gate, a missing MCP POST body, and
  webhook.site list-valued headers; fixes were rerun against the retained
  callback until all six webhook tools passed. Evidence:
  `artifacts/mcp-eval/20260912T200000Z-webhook-live/`.

## Evaluation result

Offline structural and local configuration tests passed. OpenCode and isolated
Codex MCP discovery connected to the same bridge. Live behavioral comparisons
were intentionally not scored: three matched, quota-bearing runs per provider
were not necessary to prove the reproduced installation/drift defects. The
honest result is an operational Codex gain and shared parity improvement, not
evidence that Codex produces higher-quality hunt decisions than Claude.

Recorded checks: 53 repository tests passed; both 607-file/628-file generator
checks passed; repeat generation produced identical hashes; compilation and
`git diff --check` passed; initializer self-test passed; the doctor reported all
three installed CLIs and a healthy portal; isolated Codex install/install/list/
remove/remove passed; OpenCode MCP connected from root and a linked program
workspace. One bounded read-only Codex root smoke loaded the shared architecture,
`codex` identity, durable-state rule, and operator submission gate. Memory was
rebuilt and Graphify retrieved the doctor, parity tests, and workspace
initializer for `Codex harness installation parity`.
