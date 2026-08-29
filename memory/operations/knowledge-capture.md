---
type: operations
status: current
tags: [memory, source-of-truth]
---

# Knowledge capture

Use the narrowest durable store:

| Information | Source of truth |
|---|---|
| Assets, endpoints, observations, hypotheses, findings, evidence | Portal |
| Current objective, attempts, dead ends, next action | Program continuity files |
| Scope, policy, private artifacts, authenticated material | Ignored program workspace |
| Reusable techniques, patterns, decisions, research, lessons | `memory/` |
| Reusable tool commands, caveats, false positives, and fallbacks | `memory/tools/` |
| Code behavior and agent instructions | Repository source and `.claude/` |

Before writing a memory note, remove target identifiers, tokens, cookies,
personal data, and raw private responses. Link to the portal record or local
artifact by stable identifier instead of duplicating it.

See [[repo-architecture]], [[program-workspaces]], and [[hunt-lifecycle]].
