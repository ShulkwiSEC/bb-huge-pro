---
name: project-inspectiv-tester-username
description: "Operator's Inspectiv X-Inspectiv-Tester username on this machine is shulkwisec"
metadata:
  node_type: memory
  type: project
  originSessionId: 2f2e3fc5-d2af-462e-afdf-381716bb27fb
  modified: 2026-10-09T14:05:01.179Z
---

For Inspectiv programs, every testing request must carry `X-Inspectiv-Tester: shulkwisec`
— `shulkwisec` is this operator's Inspectiv tester username on this device. Missing the
header can make an otherwise valid report ineligible for a bounty.

**Why:** Inspectiv enforces a per-researcher tester header platform-wide; it ties traffic
to the researcher for eligibility.

**How to apply:** Set the header on all Inspectiv hunting traffic (curl/httpx/browser).
It is a username, not a secret — it grants no access by itself; per-program account
credentials are separate. Pinned in `.claude/references/report-style-inspectiv.md`,
`.claude/CLAUDE.md`, and `memory/platforms/inspectiv.md` (same precedent as the Intigriti
tester address in `.claude/rules/intigriti.md`). Related: [[reference_intigriti_program_init]].
