---
type: tool-playbooks
status: current
tags: [bug-bounty, tools, playbooks]
---

# Tool playbooks

Reusable, sanitized operational knowledge for programs already available to the
hunting environment. Query before use; update after a run only when it teaches a
repeatable command, prerequisite, parsing rule, caveat, false positive, or fallback.

## Selection

Use tools for repeatable breadth and manual work for context and proof:

| Signal or task | First choice | Manual responsibility |
|---|---|---|
| WordPress detected | [[wpscan]] | Confirm exposed component/version and real impact |
| Known vulnerability templates | Nuclei | Reproduce independently; reject template false positives |
| Content/parameter discovery | ffuf | Interpret response differences and test authorization/logic |
| Suspected SQL injection | sqlmap after a manual differential signal | Confirm injection context, safety, and impact |
| Generic web fingerprinting | httpx/WhatWeb/Nikto as appropriate | Validate technology and prioritize hypotheses |

## Note contract

Each `memory/tools/<tool>.md` should contain: when to use, preflight, safe baseline,
focused modes, evidence/verification, known caveats, and last validated version/date.
Commands use placeholders such as `https://TARGET` and must not contain secrets or
private program data. See [[knowledge-capture]] and [[hunt-lifecycle]].
