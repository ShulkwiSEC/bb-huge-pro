---
name: agent-acceptance-test
description: Run a real AI provider non-interactively against an MCP server or agent workflow, inspect its transcript and durable side effects, and determine whether it is ready for live use.
---

# Agent acceptance testing

Use an independent provider process to test discovery, reasoning, tool calls, and observable results together. Unit tests remain required; this catches configuration and runtime failures they cannot.

## Contract

1. Write a bounded `GOAL.md` that names the server, every capability to exercise, observable assertions, allowed external mutations, cleanup expectations, and a hard stop. Do not give the agent the expected transcript or implementation details.
2. Store the goal, provider transcript, and a compact result summary under a timestamped evaluation directory. Never record secrets; use launchers that load credentials from the environment.
3. Run from the repository containing the provider configuration. Useful non-interactive forms:

```bash
opencode exec --approve-for-me "Execute the goal and ship it following the instructions in @GOAL.md" --skip-git-repo-check
opencode run --auto "Execute the goal and ship it following the instructions in @GOAL.md"
opencode -p --permission-mode auto "Execute the goal and ship it following the instructions in @GOAL.md"
```

Redirect stdout and stderr to the evaluation transcript when reproducibility matters. Auto-approval is appropriate only when `GOAL.md` narrowly pre-authorizes every mutation; otherwise keep interactive approval. Provider syntax changes, so check local `--help` rather than guessing flags. The tester may use any installed provider—the method and acceptance criteria must not depend on opencode-specific behavior.

4. Independently verify the transcript against server logs, API/database state, generated files, and external callbacks. A claimed tool call is not proof.
5. Classify each tool as PASS, FAIL, or NOT RUN. Test failure handling and tenant/ownership boundaries when relevant. Never weaken authorization or use production targets merely to improve coverage.
6. Fix root causes, rerun only the affected path, then run the ordinary regression suite. Remove disposable external resources where supported; label retained test records clearly.

For stateful MCPs, use unique correlation IDs so create/list/generate/callback/refresh/detail/delete paths can be tied to one run without confusing prior data.
