---
type: workflow
status: current
tags: [bug-bounty, workflow]
---

# Hunt lifecycle

1. Confirm authorization, scope, prohibited actions, and rate limits.
2. Resume Portal state and `PROGRESS.md` before collecting new data; verify the next action against current Portal records.
3. Fingerprint the surface, query [[tool-playbooks]], and use installed specialist
   tools for repeatable breadth; do not recreate mature scanners by hand.
4. Build an asset and attack-surface model with provenance.
5. Turn observations into explicit, falsifiable hypotheses.
6. Test minimally and safely; manually verify tool leads and record evidence.
7. Validate reproducibility, exploitability, scope, and real-world impact.
8. Draft a platform-specific report and request approval before submission.
9. Capture reusable patterns, tool knowledge, and lessons without private data.

See [[evidence-discipline]], [[validation]], [[reporting]], [[patterns]], and
[[knowledge-capture]].
