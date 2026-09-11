# Interactive session resume

Use this checklist when starting or resuming a normal Claude, Codex, or OpenCode
session. The portal and workspace files are the source of truth; chat history is
not.

## Build a compact situation report

1. Load the program brief and local scope/policy files.
2. Reconcile `.bb-hunt-progress` with newer portal records and answered Inbox
   messages.
3. List only the top actionable state:
   - up to five open/testing `hot` or `warm` Observations, ordered by priority;
   - incomplete coverage checks;
   - the current next action from `.bb-hunt-progress`;
   - the most recent blocker or failed approach.
4. Show record IDs and one-line rationales. Fetch full records only when chosen.
5. State the next single action before testing.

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

1. Check scope and existing work.
2. Choose one endpoint and vulnerability class.
3. Run one discriminating test.
4. Save request/response evidence immediately.
5. Update the Observation, Hypothesis, Finding, or coverage check.
6. Update `.bb-hunt-progress` with the result and next action.

Start a fresh interactive session when context becomes noisy. The next session
rebuilds this situation report from durable state instead of depending on a
provider-specific resume API.

## Stop conditions

Stop cleanly when there is no actionable queued work, the program's time/rate
limit is reached, testing needs an operator-only decision, or the next action is
outside scope. Record the reason and a precise resume action before ending.
