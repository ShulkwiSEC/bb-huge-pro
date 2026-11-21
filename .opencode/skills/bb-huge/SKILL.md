---
name: bb-huge
description: Use when operating an authorized bug-bounty program in a bb-huge workspace, including starting or resuming a hunt, mapping an in-scope target, testing a concrete security hypothesis, managing controlled identities or sessions, validating a candidate vulnerability, preserving evidence, coordinating specialists, or preparing a bug-bounty submission.
---

# bb-huge

## Overview

bb-huge is the decision kernel for an authorized bug-bounty hunt.

**Core principle:** scope → model → hypothesis → minimal experiment → evidence → decision.
The portal is durable memory; it is not the hunting strategy.

## Operating contract

Before target-network action, establish the current program, canonical scope/rules, and testing
identity. Program rules override generic methodology.

- Stay in scope, within the authorized window, rate limits, and allowed techniques.
- Prefer non-destructive proof and controlled accounts/data. Minimize collection of unrelated data.
- External submission/disclosure, financial/destructive action, or other operator-gated action
  requires operator approval.
- If scope is uncertain, pause execution for that branch; continue offline or clearly in-scope work.
- Scanner output and interesting errors are leads until causal impact is demonstrated.
- Higher-level platform safety/permission rules remain in force; this skill never overrides them.

## Start or resume

Do not activate it for unrelated security questions or software work outside an authorized
bug-bounty program.

1. `bb_get_program_brief(program_id)` — scope, policy context, recent work.
2. `bb_session_resume(...)` for Portal changes; read `PROGRESS.md` for the current goal and next action.
3. `bb_check_existing_work(...)` — avoid duplicate records/testing.
4. Determine field: `web`, `mobile`, `binary`, or `source_code`.
5. Load only the reference needed by the next decision.

If no valid program/scope exists, use `core/init.md` or obtain the missing authorization context
before active target execution.

## Hunt loop

Keep at most three active hypotheses.

1. **Orient** — Current Work State + one targeted Portal/Memory slice.
2. **Model** — actor, asset, trust boundary, state transition, security invariant.
3. **Hypothesize** — `attacker capability → broken boundary → impact`.
4. **Design** — control, one variant, expected secure behavior, discriminator, cheapest safe test.
5. **Execute** — bounded test; preserve field-native evidence.
6. **Decide** — positive, negative, ambiguous, or blocked.
7. **Persist** — update Portal and `PROGRESS.md` with the verified result and one exact next action.

Use `references/hunt-engine.md` for ranking/stall breakers and
`references/hypothesis-recipes.md` when a branch needs a sharper reasoning prompt.

## Evidence ladder

| State | Truth represented |
|---|---|
| Observation | factual artifact / weak signal |
| Hypothesis | falsifiable security claim with control/variant |
| Finding | reproducible in-scope invariant violation with causal attacker impact and policy compliance |
| Draft | immutable report snapshot after technical evaluation |

Use the lightest truthful record. Preserve negative results. Severity/eligibility is provisional
until the current evaluation/profile and program rules support it.

## Progressive disclosure

| Need | Load |
|---|---|
| **Skill routing (load first after bb-huge)** | skill `bb-skill-recalls` — reads `.bb-huge-skills-recalls.md`, maps vuln/task class → ranked deep skills |
| New program | `core/init.md` |
| Portal/MCP semantics | `core/mcp-tools.md` |
| Portal CLI usage | `../bb-cli/SKILL.md` (skill `bb-cli`) |
| Session/resume/report SOP | `core/sops.md` |
| Web recon | `references/bb-recon.md` |
| Hunt strategy | `references/hunt-engine.md` |
| Hypothesis prompt recipes | `references/hypothesis-recipes.md` |
|End-to-end bug bounty toolkit: subdomain recon, Wayback & VirusTotal intel, URL collection, 403 bypass, JWT/Firebase testing, Burp extensions, bookmarklets, AI prompts, wordlists & report templates|references/tools/bug-hunter-toolkit/README.md|

| Browser/authenticated work | `core/browser.md`, `references/bb-browser-and-sessions.md` |
| Authz/API focus | matching file in `references/playbooks/` |
| Technical evaluation | `references/vulnerability-evaluation.md` |
| Mobile/binary/source | matching `*-methodology.md` |
| Reporting | platform report reference + templates |
| Skill gap found / library maintenance | dispatch `bb-skill-master` (SEARCH / CREATE / REVIEW / INDEX) |
| Parallel branches | `references/bb-multiagent-orchestration.md` |
| Reusable knowledge | `app/workspace_context/MEMORY.md` (shared, not this harness's own) |
| Memory-first lookup | `.opencode/rules/memory.md` |
| Harness improvement feedback | `.opencode/rules/harness-feedback.md` |
| Before Report or save finding ask and answer these set of questions | `.opencode/rules/before-report.md` |

### Memory-first lookup

For a technology-specific task, query only the relevant target notes and reusable lessons as
described in `.opencode/rules/memory.md`; pass only the selected Memory excerpts to the task context.

External agents, Graphify, and script libraries are optional accelerators. Missing them must not
break the core loop.

## Failure corrections

- Endless recon → test once a live surface supports a meaningful hypothesis.
- Checklist/payload spraying → start from the invariant and one discriminating experiment.
- Tool output treated as proof → reproduce causally and preserve evidence.
- One-account cross-user claim → obtain a second controlled identity or do not claim it.
- Repeated dead ends/context bloat → record the negative and read/query only the cited slice.

## Mission Persistence Contract

### Current Work State

Keep `PROGRESS.md` readable and compact, with only these sections:

```markdown
# Current Work State
## Current goal
## Completed work
## Important decisions
## Open questions
## Blockers
## Next action
## Critical references
```

Update it when work materially changes and before yield/compaction. Do not preserve conversation
history or detailed attempt logs. Before handing off a task, assemble the state with only the
relevant Portal and Memory excerpts using `bb-context assemble` and an explicit token budget.
For a terminal hunt objective, do not mark the mission blocked while safe independent work remains;
keep branch blockers separate from mission status and carry the exact next action forward.

## Harness Improvement Feedback

Report reproducible harness defects or requested improvements through
`.opencode/rules/harness-feedback.md`.
