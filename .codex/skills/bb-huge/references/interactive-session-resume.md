# Interactive session resume

Use this checklist when starting or resuming a normal Claude, Codex, OpenCode, or
Copilot CLI session. Portal records, Memory, and `PROGRESS.md` are the durable sources;
chat history is not.

## Build a compact situation report

1. Load the program brief and local scope/policy files.
2. Read `PROGRESS.md` and reconcile it with current Portal records and
   answered Inbox messages.
3. Before replaying any mutation, search durable records for its exact item and
   evidence reference; reuse the existing record instead of creating a duplicate.
4. List only the top actionable state:
   - up to five open/testing `hot` or `warm` Observations, ordered by priority;
   - incomplete coverage checks;
   - the current next action and blockers from `PROGRESS.md`;
   - only completed work and decisions that affect the next task.
5. Show record IDs and one-line rationales. Fetch full records only when chosen.
6. State the next single action before testing. For a delegated task, retrieve
   only its needed Portal/Memory excerpts and build the packet with
   `bb-context assemble --task "<action>" --token-budget <N>`.

Suggested format:

```text
Pipeline: <observations> observations · <hypotheses> hypotheses · <findings> findings
Top signals: #<id> [hot|warm] <title> — <rationale>
Coverage gaps: <endpoint> × <vulnerability class> (#<id>)
Inbox: #<id> <answered operator question>
Recent blocker: <one line>
Next: <one concrete, currently safe action>
```

## Work loop

For each action:

1. Observe: read `PROGRESS.md`, newest relevant evidence, scope, and existing work.
2. Orient: compare them with the objective; identify assumptions and an
   alternative explanation.
3. Decide: choose one endpoint, vulnerability class, discriminating test,
   expected evidence, and owner.
4. Act: run the smallest safe test or delegated task.
5. Verify: save evidence and update the corresponding portal record.
6. When work materially changes, update `PROGRESS.md` with the current goal,
   completed work, decisions, open questions, blockers, next action, and critical
   references. Do not retain an event log or detailed attempt history.

Start a fresh interactive session when context becomes noisy. The next session
rebuilds this situation report from durable state instead of depending on a
provider-specific resume API.

## Persistence and terminal conditions

If the operator supplied a terminal objective (for example, "do not stop until
high/critical"), an empty queue or blocked branch is not a mission stop condition. Specifically,
do not mark the hunt blocked while safe independent work remains.

1. Record the branch blocker and release its claim.
2. Rotate to another in-scope asset, vulnerability class, specialist, passive
   source, or unresolved observation/hypothesis/coverage gap.
3. Before saying no independent work remains, execute at least three relevant
   `hunt-*` checklists not yet used in this program and record their results.
4. For operator-only input, send one precise `bb_ask_operator` request and keep
   the mission active. Record the pending Inbox ID and blocked branch in
   `PROGRESS.md`; the provider turn may end while the work remains resumable.

Terminate the mission only after the requested outcome is verified, the operator
explicitly approves stopping, the authorization window expires, or every further
action would violate scope, policy, safety, or law. A rate limit pauses active
requests; use the interval for passive/offline work and resume afterward.
