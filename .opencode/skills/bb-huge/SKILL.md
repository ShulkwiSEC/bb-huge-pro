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
6. Before choosing a hunt branch or consequential action, call `bb_graph_learning_context(program_id)` and carry relevant human/agent/tool feedback into the decision. The bounded response balances event types and prioritizes action/review outcomes; treat it as prior guidance, then verify against current evidence.
7. `bb_graph_query(program_id, ref=f"program:{program_id}")` for a program-wide orientation pass, or `bb_graph_query(program_id, ref=<asset/host ref>)` to pull the evidence already linked around a specific target before re-reading raw recon files. The graph is recon, portal, and learning history joined by evidence, not a separate map — query it first; fall back to raw files only for detail the graph does not carry.

If no valid program/scope exists, use `core/init.md` or obtain the missing authorization context
before active target execution.

## Hunt by the graph, not just the files

The program graph (`bb_graph_query` / Portal **Graph** tab) is a program-scoped join of automated
recon, prior agent/human observations, hypotheses, identities, pipeline jobs, and learning events,
each edge a typed, directional fact (a registered predicate such as `LEAKS_FIELD_FROM_INPUT` or
`SATISFIES_REQUIRED_PARAM`, with props and a numeric confidence) marked `observed`, `inferred`,
`structural`, or `human` with its source record and review state. A human explores it by eye — pan to a node, glance at its neighbors, click one, repeat.
`bb_graph_query` defaults to `depth=1, direction=out`: one call shows one hop. You get the same
exploration by **walking it in repeated calls**, not by expecting one call to return the map:

0. **For attack paths start with chains.** `bb_graph_query(program_id, mode="chains")` returns
   cross-endpoint and cross-host data-flow chains (what one endpoint leaks that the next requires), best
   first, as compact text ending in an outcome. Narrow with `outcome=`, `host=`, `from_ref=` or
   `min_confidence=` (compared to the chain score). A `~inf` hop is dashed amber (`inferred`): a guess
   built from observed premises, capped at 0.70. Before you report it, replay the cited HTTP pair (each chain ends with a `NEXT verify hop N` line naming the request to
   replay and the exact `relationship:<id>` to review) and check the leaked value really satisfies the
   next request. Record the verdict with `bb_graph_record_learning(event_type="relation_review",
   outcome="correct"|"incorrect"|"inconclusive", subject_ref="relationship:<id>", evidence_ref=..., actor=...,
   rationale=...)`; the review survives rebuilds. A chain with
   `outcome: null` is open-ended: no stated impact, do not invent one. Chains appear only from attached HTTP
   pairs (`bb_attach_http_pair`) whose host is already a graph asset. `mode="ontology"` lists every predicate
   with its domain, range and props; `typed_only=true` drops wiki-style links.
1. **Start broad.** `bb_graph_query(program_id)` with no `ref` lists the program's top nodes ranked
   by tier/signal strength — the rough equivalent of the portal's "Program overview" reset. Use this
   to pick a first node worth centering on, or jump straight to a known asset (`ref="host:api.target.com"`).
2. **Expand from that node.** `bb_graph_query(program_id, ref=<node>, direction="both", depth=2)`
   returns its neighborhood: supporting recon rows, related endpoints/identities/hypotheses, and any
   human corrections, each edge tagged with its assertion class, truncated at `limit` (default 200,
   cap 500) nodes total. On a hub node (the program root, a high-fan-out host) that cap is hit fast —
   pass a smaller `limit` (e.g. 30-50) or `direction="out"` only on a hub to keep the response a size
   you can actually read, then widen once you've picked a narrower node to center on.
   - If `ref` is a substring and matches more than one node, the response sets `ambiguous: true` with
     a `nodes` candidate list — do not guess; re-query with one candidate's exact `ref`
     (`"<kind>:<canonical_key>"`) from that list.
3. **Pick a neighbor and re-center.** From the returned `edges`/`nodes`, choose the ref most relevant
   to the current hypothesis and call `bb_graph_query` again with that ref as the new center. This is
   the actual "seeking around" step — one query is one hop, so reaching a node three hops away takes
   three successive calls, each one informed by the last response, not one deep call.
4. **Trace provenance, don't assume it.** `direction="lineage"` on a node returns the shortest path
   back to the program root — use it to see *why* a node is in the graph at all. For the raw row
   behind a node or edge, call `bb_graph_source_records(program_id, path, offset)` rather than opening
   the recon file directly.
5. **Prefer the gap queues over blind wandering** when you don't have a specific target yet:
   - `bb_graph_unlinked_nodes(program_id)` — recon signals with no evidence relationship yet; a
     direct source of untested leads.
   - `bb_graph_review_queue(program_id)` — `inferred` (heuristic/text-derived) links still needing
     review. Never treat an `inferred` edge as fact; verify it against the cited source record first.
   - `bb_graph_contradictions(program_id)` — nodes with conflicting human/agent review history;
     resolve or explicitly flag before relying on the relationship.
   Each entry gives you a starting `ref` — expand from it using step 2 above.
6. **Know when to stop.** Stop walking a branch when a query returns zero new edges, when the
   neighborhood keeps resolving back to nodes you already visited, or once you've gathered enough
   evidence to decide the hypothesis — not after a fixed number of hops.
7. A `structural` edge (e.g. root `contains`) only organizes navigation — it is never evidence that
   two facts are related; do not cite it as support for a hypothesis.
   Provenance edges (`supports`, `mentions_host`, `produced`) are likewise not semantic links. Derivations
   are exactly `observed | inferred | structural | human`; `human` is a durable assertion you or a person
   recorded by a person with `outcome="corrected"` and a registered predicate (`corrected_props` for edge props; agents
   are refused, and an agent's `correct`/`incorrect` verdict is only `agent_reviewed`).
8. After an exploratory pass, write what you learned back with `bb_graph_record_learning` (recall
   usefulness, a correction, or an action outcome) so the next agent or human session starts its own
   walk already knowing what you found, instead of re-deriving it.

## Hunt loop

Keep at most three active hypotheses.

1. **Orient** — Current Work State + one targeted Portal/Memory slice + a `bb_graph_query` pass on the asset/hypothesis in play.
2. **Model** — actor, asset, trust boundary, state transition, security invariant.
3. **Hypothesize** — `attacker capability → broken boundary → impact`.
4. **Design** — control, one variant, expected secure behavior, discriminator, cheapest safe test.
5. **Execute** — bounded test; preserve field-native evidence.
6. **Decide** — positive, negative, ambiguous, or blocked.
7. **Persist** — update Portal and `PROGRESS.md` with the verified result and one exact next action. Record meaningful skill/knowledge use, human review, and hypothesis outcomes with `bb_graph_record_learning`; after acting on a recorded `next_action`, record its `action_outcome` against the returned action reference. Keep the human and agent contributions in the same program graph and preserve who supplied each decision.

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
