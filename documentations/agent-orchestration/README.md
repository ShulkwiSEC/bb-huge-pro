# Durable Agent Execution and Multi-Agent Orchestration

## Executive summary

ReAct, OODA, persistent state, parallel subagents, and continuous execution are
not competing orchestration methods. They operate at different layers:

| Layer | Mechanism | Purpose |
|---|---|---|
| Decision | OODA | Reassess the situation before choosing an action |
| Tool use | ReAct | Interleave model decisions, actions, and observations |
| Durability | Checkpoints and an event ledger | Resume without relying on chat context |
| Concurrency | Atomic claims, leases, and ownership | Prevent duplicate simultaneous work |
| Control | Bounded continuous loop | Continue toward success without creating an infinite loop |
| Assurance | Verification, traces, and evals | Distinguish activity from progress |

The recommended bb-huge design is a manager-worker system. A lead owns the
mission, durable cursor, task claims, routing, and synthesis. Specialists own
bounded tasks and return evidence-backed handoffs. The portal remains the
authoritative operational store; `.bb-hunt-progress` is a compact resume cursor,
and `.bb-hunt-progress.jsonl` is its append-only audit trail.

The key engineering conclusion is that prompts can direct behavior but cannot
guarantee concurrency or durability. Hard guarantees belong in the portal and
runtime: atomic conditional updates, owner-checked releases, renewable claims,
idempotent mutations, bounded execution, and deterministic tests.

## 1. ReAct: reasoning coupled to environmental feedback

The ReAct paper introduced an interleaved pattern in which a model updates its
plan while acting on an external environment. Reasoning helps maintain and
revise the plan; actions retrieve information that corrects unsupported model
assumptions.^1 Google Research describes the same two-way relationship as
reasoning that guides action and action that supplies new evidence.^2

For a tool-using security agent, the useful abstraction is:

```text
Thought/decision → Action/tool call → Observation/tool result → revised decision
```

This should not be implemented as a demand to expose a model's private,
token-by-token chain of thought. The durable record needs concise operational
rationale: material facts, assumptions, confidence, selected action, expected
evidence, observed result, and next action. This is enough for review and resume
without filling state with unverifiable prose.

Best practices:

- Ground each cycle in the newest tool result and authoritative records.
- Define the expected discriminating evidence before acting.
- Treat a status code, scanner result, or subagent assertion as an observation,
  not a conclusion.
- Name a plausible alternative explanation before accepting a positive signal.
- Group closely related read-only calls into one decision cycle; forcing a full
  essay before every file read adds cost without improving control.
- Persist the outcome after meaningful state transitions, not every token.

Common failure modes are action loops with no new evidence, plans that survive
contradictory observations, verbose reasoning that displaces evidence, and tool
results accepted without independent verification.

## 2. OODA: orientation is the high-value step

John Boyd's OODA model is commonly summarized as Observe, Orient, Decide, Act,
but Boyd's original briefing material presents orientation as a synthesis of
prior experience, new information, analysis, and changing circumstances rather
than a simple four-box checklist.^3 Applied to agents, the value is repeated
re-orientation: each observation can invalidate the task decomposition,
confidence, ownership, or next action.

The mapping used by bb-huge is:

| OODA | ReAct | bb-huge operation |
|---|---|---|
| Observe | Observation | Load cursor, portal record, scope, prior attempts, and tool result |
| Orient | Thought | Compare evidence with objective; identify assumptions and alternatives |
| Decide | Thought/action selection | Choose one bounded action, owner, confidence, and expected proof |
| Act | Action | Execute a safe tool call or dispatch a specialist |
| Re-observe | New observation | Verify, checkpoint, and begin the next cycle |

OODA does not replace ReAct. OODA supplies a disciplined decision frame; ReAct
supplies the model/tool interaction pattern. Combining them avoids two weak
extremes: an agent that thinks without testing and an agent that calls tools
without updating its model of the task.

## 3. Persistent state: separate cursor, records, and knowledge

Agent context is a cache, not durable truth. Anthropic's production research
system saves its plan to memory before context truncation and lets the lead
synthesize fresh subagent results.^4 LangGraph distinguishes thread-scoped
checkpoints from cross-thread stores and notes that checkpoints enable resume,
human intervention, and fault tolerance.^5 Its execution documentation also
warns that resumed nodes may run again, so side effects need idempotency keys,
upserts, or read-before-write checks.^6 OpenAI's Agents SDK similarly offers
several state strategies and cautions against mixing client-managed and
server-managed history in a way that duplicates context.^7

bb-huge needs three state classes:

1. **Operational truth:** portal records, queue ownership, lifecycle state,
   evidence metadata, and operator Inbox messages.
2. **Execution cursor:** the latest compact mission state in
   `.bb-hunt-progress`, backed by append-only events in
   `.bb-hunt-progress.jsonl`.
3. **Durable knowledge:** reusable, sanitized conclusions in `memory/`, indexed
   by Graphify. This is not the place for live claims or secrets.

A useful execution cursor contains:

```text
mission state + success criteria
provider/session identity + checkpoint timestamp
current program/record/branch + confidence
active task key + owner + claimed_at
completed task keys + evidence references
attempts + dead ends
pending operator message IDs + applied answers
one next action + owner + expected evidence
```

Checkpoint at semantic boundaries: before a risky mutation, before and after a
delegation, after a result changes the plan, before context compaction, and
before yielding. Reconcile the cursor with newer portal records on resume. If
they differ, the portal wins and the discrepancy becomes an audit event.

Pro tips:

- Use stable identifiers, not titles, as replay keys.
- Store evidence references instead of raw responses in the cursor.
- Make mutations read-before-write and idempotent so a resumed turn cannot
  duplicate a finding, note, report draft, or external action.
- Keep secrets out of checkpoints, prompts, traces, and handoffs.
- Retain an append-only history for diagnosis but prune or compact old context
  before feeding it back to the model.

## 4. Parallel subagents without duplicate work

The strongest production guidance supports an orchestrator-worker pattern for
breadth-first, independent work. Anthropic reports large gains on its internal
research evaluation, but also reports roughly 15 times the token use of chat and
warns that tightly dependent tasks are poor candidates for multi-agent work.^4
Its current Claude Code documentation recommends parallel subagents for
independent investigations and focused agents with limited tools.^8 OpenAI's
manager pattern keeps one agent in control of workflow and user interaction,^9
while Codex uses isolated threads or worktrees for parallel tasks.^10 OpenCode
provides project-defined subagents and task allowlists so the primary agent can
invoke only approved roles.^11

Parallelism is appropriate when tasks have independent inputs, independent
write sets, separate evidence paths, and a clear aggregation rule. Examples are
recon on separate assets, validation of unrelated hypotheses, or multiple
falsifiable branches that only return read-only evidence to one primary owner.
Sequential chains, shared-file edits, ambiguous scope, and tasks waiting on the
same prerequisite should stay serial.

### Ownership protocol

Use a stable task key:

```text
<program_id>:<queue_kind>:<record_id>
```

The lead performs `fetch → atomic claim` for one item before fetching another.
Fetching a whole batch first is unsafe because every read can return the same
unclaimed item. A conditional claim succeeds for one owner and returns a
conflict for every other owner. The worker renews the claim while active, and
only the matching owner may release it.

This is a lease, not a permanent lock. Kubernetes uses renewable Lease objects
and heartbeat timestamps for distributed coordination; the same pattern keeps
abandoned work recoverable without allowing healthy workers to be mistaken for
dead ones.^12 In bb-huge, calling `bb_claim_work_item` again with the same
`claimed_by` refreshes `claimed_at`. Stale recovery remains the fallback after
the owner stops renewing.

### Dispatch checklist

- Confirm the tasks are independent and their mutation/artifact paths do not
  overlap.
- Claim each task key immediately with a stable provider/session identity.
- Record the owner, claim time, task key, and expected output in continuity.
- Pass the minimum scope, evidence references, prior dead ends, and required
  handoff fields; exclude broad secrets and raw vault content.
- Renew claims during long work.
- Review every result against stored evidence; merge by proof, not consensus.
- Mark completion or record the blocker before releasing the claim.

No prompt can make shared filesystem writes conflict-free. Provider-native
worktrees or explicitly separate artifact paths are required when parallel
workers edit files. Claude supports isolated contexts and worktree-based forks,
Codex exposes parallel worktrees, and OpenCode uses independent child sessions;
the lead still owns integration and verification.^8 ^10 ^11

## 5. Continuous loop prompt: persistent, bounded, and resumable

“Continue until done” is incomplete. A reliable loop specification needs a
trigger, objective, success criteria, state cursor, iteration body, verification
rule, no-progress rule, approval boundaries, and terminal states. Both Claude's
Agent SDK and OpenAI's Agents SDK expose maximum-turn or budget controls because
open-ended prompts can run indefinitely or stop at runtime limits.^13 ^14

The recommended shared prompt contract is:

```text
Recover durable state.
While the mission is active:
  Observe current evidence, claims, scope, and prior attempts.
  Orient against the objective and success criteria.
  Select one unclaimed bounded task; claim it before dispatch.
  Act locally or delegate only independent owned work.
  Verify the result against evidence.
  Checkpoint completed work, claims, blockers, and one next action.
  Continue while safe executable work remains.
On repeated no-progress, close the branch and rotate.
Before yielding, persist one explicit terminal/checkpoint state.
```

Terminal states are:

- `completed`: all declared success criteria are verified;
- `awaiting_input`: every safe executable branch requires a recorded operator
  answer or approval;
- `stopped`: the operator stopped the mission or authorization expired; and
- `safety_stop`: every remaining action violates scope, policy, safety, or law.

Context compaction, turn limits, and budget limits are checkpoint boundaries,
not evidence of completion. A new provider session resumes from durable state.
The prompt does not override permissions, approval gates, or runtime limits.

### No-progress circuit breaker

Continuous execution must distinguish persistence from repetition. Each
iteration must create evidence, change durable state, or eliminate a branch.
After two equivalent failures, re-orient and select a materially different
test. A third no-progress attempt records the dead end and rotates to another
branch. This prevents token-burning loops while preserving the mission.

## 6. Verification and observability

An orchestration system should measure outcomes rather than the appearance of
activity. Useful deterministic checks include:

- exactly one successful claim under concurrent attempts;
- same-owner renewal succeeds and preserves ownership;
- another owner cannot release the claim;
- completed work leaves the ready queue;
- resume does not replay an existing mutation;
- every provider receives the same shared execution contract; and
- every yielded mission has a terminal/checkpoint state and next action.

Tracing should link a mission, provider session, task key, agent, tool call,
handoff, and evidence reference. OpenAI's Agents SDK traces generations, tool
calls, guardrails, and handoffs, and supports grouping multiple runs under one
workflow.^15 Claude exposes lifecycle hooks for pre/post tool use, stop,
subagent start/stop, and pre-compaction events.^13 These facilities are useful
for telemetry and enforcement, but sensitive tool inputs and outputs should be
excluded or redacted.

Model-based evaluation can supplement deterministic tests for routing and
handoff quality, but it should not replace invariants such as atomic ownership,
scope checks, idempotency, and evidence existence.

## 7. Provider integration

The canonical source remains `.claude/`; generators create the Codex and
OpenCode copies.

| Provider | Native mechanism | Shared bb-huge contract |
|---|---|---|
| Claude | Project rules, custom subagents, hooks, resumable sessions/worktrees | `.claude/rules/orchestration.md`, `team-mode.md`, `memory.md`, `hooks.md` |
| Codex | Generated native roles, collaboration tools, isolated parallel work | Generated `.codex/rules/*` and `.codex/agents/*.toml` |
| OpenCode | Primary/subagent modes, task permission allowlist, child sessions | Generated `.opencode/rules/*` and `.opencode/agents/*.md` |

Provider syntax differs, but mission state and ownership do not. Every provider
uses its own identity, the same portal queue, the same task key, the same
checkpoint fields, and the same evidence-backed handoff. This makes provider
switching a resume operation rather than a restart.

## 8. Implemented changes

The repository implementation adds the shared OODA/ReAct execution cycle and a
bounded continuous mission loop to the canonical orchestration rule. It expands
the persistent cursor contract, corrects the team dispatch order to
fetch-and-claim immediately, requires lease renewal, and adds pre-yield claim
reconciliation.

The work-queue API now:

- returns `outcome: claimed` for a new atomic claim;
- treats a claim by the same owner as a lease renewal;
- rejects another owner's claim; and
- requires the matching `claimed_by` value for an atomic release.

The MCP schema exposes the same contract. New program workspaces include mission
state, success criteria, active claim, and completed task-key sections. Harness
tests verify that the generated Claude, Codex, and OpenCode rules contain the
same execution contract and that the owner field is mandatory for release.

Existing workspaces are upgraded idempotently by `ensure_program_workspace`:
their prior status, objective, evidence, and dead ends remain intact while the
new cursor sections and a `continuity_schema_upgraded` ledger event are added.
OpenCode's standalone `context.md` is generated from the canonical
`.claude/provider-contexts/opencode.md`; Codex uses root `AGENTS.md` plus its
generated rules, and `.codex/prompts/` has no configured prompt files.

The implementation intentionally does not add a new agent framework or
dependency. The existing portal, provider-native subagent runtimes, workspace
files, and harness generators already supply the required primitives.

## 9. Write-hook implementation

Hooks are useful for deterministic enforcement at the trust boundary, not for
replacing the model's reasoning. The repository now uses each provider's native
write interception mechanism: Claude `PreToolUse`, Codex `PreToolUse` hooks
enabled by `[features].hooks`, and OpenCode's `tool.execute.before` plugin hook.
Each blocks writes to generated rules/agent files and secret material while
leaving `.claude/` editable as the canonical source. The hook is intentionally
small and path-based; scope, portal identity, claims, and evidence remain
server-side responsibilities.

Provider references: [Claude Code hooks](https://code.claude.com/docs/en/hooks),
[Codex lifecycle hooks](https://developers.openai.com/codex/config-advanced),
and [OpenCode plugins and tool hooks](https://opencode.ai/docs/plugins/).

## Sources

1. Yao, Shunyu, et al. “[ReAct: Synergizing Reasoning and Acting in Language Models](https://arxiv.org/abs/2210.03629).” ICLR 2023.
2. Google Research. “[ReAct: Synergizing Reasoning and Acting in Language Models](https://research.google/blog/react-synergizing-reasoning-and-acting-in-language-models/).” November 2022.
3. Boyd, John R. “[Patterns of Conflict](https://www.coljohnboyd.com/static/documents/1986-12__Boyd_John_R__Patterns_of_Conflict__PDF.pdf).” December 1986 briefing.
4. Anthropic. “[How We Built Our Multi-Agent Research System](https://www.anthropic.com/engineering/multi-agent-research-system).” June 2025.
5. LangChain. “[Persistence](https://langchain-ai.github.io/langgraph/concepts/persistence/).” LangGraph documentation.
6. LangChain. “[Graph API Overview: Re-execution and Idempotency](https://langchain-ai.github.io/langgraph/how-tos/state-reducers/).” LangGraph documentation.
7. OpenAI. “[Running Agents: State and Conversation Management](https://openai.github.io/openai-agents-python/running_agents/).” OpenAI Agents SDK documentation.
8. Anthropic. “[Create Custom Subagents](https://code.claude.com/docs/en/sub-agents).” Claude Code documentation.
9. OpenAI. “[A Practical Guide to Building AI Agents](https://openai.com/business/guides-and-resources/a-practical-guide-to-building-ai-agents/).”
10. OpenAI. “[Introducing the Codex App](https://openai.com/index/introducing-the-codex-app/).” February 2026.
11. OpenCode. “[Agents](https://opencode.ai/docs/agents).” OpenCode documentation.
12. Kubernetes. “[Leases](https://kubernetes.io/docs/concepts/architecture/leases/).” Kubernetes documentation.
13. Anthropic. “[How the Agent Loop Works](https://code.claude.com/docs/en/agent-sdk/agent-loop).” Claude Agent SDK documentation.
14. OpenAI. “[Running Agents](https://openai.github.io/openai-agents-python/running_agents/).” OpenAI Agents SDK documentation.
15. OpenAI. “[Tracing](https://openai.github.io/openai-agents-python/tracing/).” OpenAI Agents SDK documentation.
16. Anthropic. “[Hooks](https://code.claude.com/docs/en/hooks).” Claude Code documentation.
17. OpenAI. “[Codex configuration](https://developers.openai.com/codex/config-advanced).” Codex documentation.
18. OpenCode. “[Plugins](https://opencode.ai/docs/plugins/).” OpenCode documentation.
