# bb-huge OpenCode instructions

OpenCode is the only supported agent harness. Load project instructions,
agents, skills, rules, references, hooks, and configuration exclusively from
`.opencode/`. Do not create compatibility files or namespaces for another
provider.

The interactive OpenCode session owns reasoning. `mcp_server.py` is the
stdio-to-REST bridge, `app/routes/api.py` owns API behavior, portal records are
durable operational truth, and `PROGRESS.md` is compact execution state. Use
`bb-context assemble` for bounded task packets from explicitly retrieved Portal
and Memory excerpts.

Program workspace artifacts are plain files, not Git repositories. Preserve
unrelated work. Never commit, push, submit a report, contact a target, or cross
an operator approval gate without explicit authorization.

Use Portal claims for simultaneous work. Claim before dispatch, renew with the
same owner, and update `PROGRESS.md` before yielding. Workers return focused
results to the lead; the lead verifies and integrates them into Portal, reusable
Memory, and `PROGRESS.md`.

Identify OpenCode-authored portal mutations as `opencode`. Scope, policy,
secret handling, safety boundaries, and approval gates always apply.

Read only the relevant `.opencode/rules/` files for the task. For codebase
questions, query `graphify-out/graph.json` before raw search when it exists.
After code changes, run `graphify update .` and the smallest tests that prove
the changed behavior.
