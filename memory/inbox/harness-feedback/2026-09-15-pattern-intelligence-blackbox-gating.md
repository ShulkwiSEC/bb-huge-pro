---
title: Make Pattern Intelligence opt-in for black-box bug bounty sessions
status: proposed
provider: codex
reported: 2026-09-15
inbox_id: bd60b313bd764e00a8076d32c7f40947
---

# Make Pattern Intelligence opt-in for black-box bug bounty sessions

## Goal
Keep black-box bug bounty/VAPT sessions focused on scoped, evidence-producing HTTP testing. Pattern Intelligence should be disabled by default for this field and explicitly enabled only when the operator asks for pattern-based planning or architecture work.

## Impact
The current default routing adds pattern retrieval, matching, trace review, and composition work before or alongside concrete target testing. That consumes agent context and operator time without proving a vulnerability. It also encourages generated session guidance to spend effort on reusable abstractions when the assigned task is a live black-box check.

This is a workflow-cost issue, not a claim that the matcher executes target actions. The feature documentation says matching is deterministic and that a match is only a lead.

## Reproduction and evidence
1. Start a program session whose task is black-box testing of an in-scope web host.
2. The canonical bb-huge skill instructs the agent: “Use Pattern Intelligence at program load and after meaningful new target evidence” (`.codex/skills/bb-huge/SKILL.md`, Pattern Intelligence section).
3. The feature exposes `bb_list_patterns`, `bb_get_pattern`, `bb_match_patterns`, `bb_compose_patterns`, instance, trace, and proposal operations (`mcp_server.py`, Pattern Intelligence tool definitions). The companion reference directs the agent to call `bb_match_patterns` immediately after loading a program.
4. Expected: perform the requested scoped recon/test first; pattern work is absent unless explicitly requested or clearly relevant.
5. Actual: the default instructions make pattern retrieval a normal session step even when no pattern output is needed for the concrete black-box task.

The architecture README was reviewed in full. It labels itself “proposed design; no production implementation exists yet,” while the repository currently contains the runtime API/MCP surface above. That documentation/implementation mismatch makes the default behavior harder to reason about and audit.

## Proposed change
Partly remove the behavior: retain Pattern Intelligence and its reviewed definitions for explicit opt-in, but remove the unconditional “at program load” instruction from the shared black-box workflow. Add a field/task gate (for example `pattern_intelligence: opt_in`) and skip all pattern tools unless the user requests them or the task is specifically pattern planning/architecture. Do not delete historical definitions or portal records.

Likely owners: `.codex/skills/bb-huge/SKILL.md`, generated `.claude`/`.codex`/`.opencode` bb-huge guidance, and `references/pattern-intelligence.md`. Keep the README status synchronized with the actual implementation.

## Acceptance checks
- [ ] A black-box bug bounty session does not call `bb_list_patterns`, `bb_match_patterns`, `bb_get_pattern`, or `bb_compose_patterns` unless explicitly opted in.
- [ ] An explicit opt-in still provides the existing deterministic matching and approval gates.
- [ ] A regression acceptance test covers both black-box default-off and architecture/research opt-in paths for Claude, Codex, and OpenCode.
- [ ] Existing Pattern definitions, instances, and portal evidence remain intact.
- [ ] Pattern documentation accurately states whether the runtime is implemented.

## Progress
- 2026-09-15: Report created after reviewing the Pattern Intelligence README and runtime/tool guidance. Next: operator review and decision to ship the opt-in gate.
