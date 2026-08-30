---
name: feedback-recon-agent-scan-intensity
description: recon-agent escalated nuclei scan intensity/reruns beyond program policy and had to be manually stopped by the user
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 33abdacf-8c77-4477-97e3-fb431424da73
  modified: 2026-08-30T10:55:49.645Z
---

When dispatching `recon-agent`, explicitly cap scan behavior in the prompt: no re-running a stalled/incomplete nuclei sweep with progressively higher rate-limits, no broad template-directory sweeps (e.g. full `cves/` set) against a bespoke/non-fingerprinted app. One pass at low intensity, then stop and report partial coverage rather than escalating.

**Why:** On [[program_workspace_init]]-created program "Flagyard Platform" (program_id=5), the recon-agent's nuclei pass stalled on a broad `exposures/`+`misconfiguration/` sweep, then it reran the scan three times with increasing rate-limits chasing full coverage. This burned the target's Cloudflare rate-limit budget and tripped a 429/error-1015 block that then blocked the next hunting phase entirely. The user had to stop the agent manually because it didn't self-limit despite the program policy explicitly banning high-intensity/destructive scanning (`.claude/rules/scriptkid.md` "lowest useful intensity first").

**How to apply:** In future recon-agent prompts, state a hard rule: single nuclei pass, accept partial/incomplete coverage as the final result, never retry with higher rate-limits to chase completion. Treat "diminishing returns" as a stop signal, not a reason to escalate. If a scan stalls, report the stall and move on — don't loop on it.
