# Interactive session resume

Use this checklist when starting or resuming a normal Claude, Codex, or OpenCode
session. The portal and workspace files are the source of truth; chat history is
not.

## Build a compact situation report

1. Load the program brief and local scope/policy files.
2. Reconcile `.bb-hunt-progress` with newer portal records and answered Inbox
   messages.
3. Before replaying any mutation, search durable records for its exact item and
   evidence reference; reuse the existing record instead of creating a duplicate.
4. List only the top actionable state:
   - up to five open/testing `hot` or `warm` Observations, ordered by priority;
   - incomplete coverage checks;
   - the current next action from `.bb-hunt-progress`;
   - the most recent blocker or failed approach.
5. Show record IDs and one-line rationales. Fetch full records only when chosen.
6. State the next single action before testing.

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

1. Observe: load the cursor, newest evidence, scope, and existing work.
2. Orient: compare them with the objective; identify assumptions and an
   alternative explanation.
3. Decide: choose one endpoint, vulnerability class, discriminating test,
   expected evidence, and owner.
4. Act: run the smallest safe test or delegated task.
5. Verify: save evidence and update the corresponding portal record.
6. Checkpoint completed/active task keys, dead ends, and one next action in
   `.bb-hunt-progress`; append the sanitized event to its JSONL ledger.

Start a fresh interactive session when context becomes noisy. The next session
rebuilds this situation report from durable state instead of depending on a
provider-specific resume API.

## Persistence and terminal conditions

If the operator supplied a terminal objective (for example, "do not stop until
high/critical"), an empty queue or blocked branch is not a mission stop condition.

1. Record the branch blocker and release its claim.
2. Rotate to another in-scope asset, vulnerability class, specialist, passive
   source, or unresolved observation/hypothesis/coverage gap.
3. Before saying no independent work remains, execute at least three relevant
   `hunt-*` checklists not yet used in this program and record their results.
4. For operator-only input, send one precise `bb_ask_operator` request and keep
   the mission active. End the provider turn only as an awaiting-input continuity
   checkpoint; do not mark the hunt blocked, complete, exhausted, or finished.

Terminate the mission only after the requested outcome is verified, the operator
explicitly approves stopping, the authorization window expires, or every further
action would violate scope, policy, safety, or law. A rate limit pauses active
requests; use the interval for passive/offline work and resume afterward.
