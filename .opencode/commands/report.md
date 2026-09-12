---
description: Triage and write a platform-ready report for a finding (forces report-writer subagent)
agent: report-writer
subtask: true
---

Triage and report finding ID $ARGUMENTS for its program: read the program brief
and full finding, reproduce with the smallest safe in-scope request, apply the
7-Question Gate, write the runnable PoC script (never `.http` alone), snapshot
a draft before any CONFIRM rewrite, and return the verdict + mutation handoff.
Never submit externally — operator approval is mandatory.
