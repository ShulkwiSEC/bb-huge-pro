---
name: script-library
description: Query, safely use, and rate reusable offensive-security methods in the shared bb-huge script catalog. Use when an agent needs a script, hunt guide, escalation playbook, or wants to record whether a retrieved method helped.
---

# Script Library

Use the shared `memory/snippets/` catalog instead of retyping or duplicating a
method. Retrieval is read-only; it never expands program scope or authorizes
execution.

## Find

```bash
bb script retrieve <technology>       # known stack: aws, java, node, ...
bb script query <vulnerability>       # known class: idor, ssrf, ...
bb graph retrieve-method "<need>"     # cross-domain natural-language lookup
```

Open only cited method READMEs. Verify `required_context`, `side_effects`, and
`safe_by_default`, then follow the linked guide or playbook before executing a
helper.

## Rate after verified use

Record one short, evidence-based signal after a method materially helps or fails:

```bash
bb script rate <method-slug> --like --reason "confirmed the expected differential"
bb script rate <method-slug> --dislike --reason "requires an unavailable authenticated role"
bb script score <method-slug> --json
```

Like means useful in the stated context. Dislike means a dead end in the stated
context, not that the method should be deleted. Never put credentials, tokens,
PII, target responses, or unrestricted session data in a reason. Skip rating when
the method was not actually tried.

