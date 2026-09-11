---
name: feedback-agents-must-be-tool-first
description: "Hunting agents must actually RUN real bug-bounty tools (ffuf/nuclei/sqlmap/wpscan/dalfox/…), not describe manual methodology."
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 149a921f-c878-4956-84aa-b386cb5c6478
  modified: 2026-09-11T17:37:44.231Z
---

Operator (2026-09-11): "for more than a month I didn't see any session use ffuf or dirb or
wpscan or any other common bugbounty tool, or even download a tool." The hand-written hunting
agents did everything manually with curl and prose — no real tooling.

**Why:** a real bug-bounty hunter is tool-first (breadth/repetition via specialist tools, then
manual verification). This is already the repo rule — `.claude/rules/scriptkid.md` — my agents
violated it. Manual-only agents are slow, miss surface, and don't reflect real hunting.

**How to apply:** every hunting agent must name the ACTUAL tools for its class with exact
invocations, `command -v`/install-if-missing, save machine-readable output, then manually verify
+ prove impact. Point agents at a shared tool-arsenal reference + `memory/tools/<tool>.md`
playbooks. Also: operator wants the real MIT-licensed community agents (0xSteph/pentest-ai-agents,
VoltAgent) DOWNLOADED and committed alongside the hand-written ones, precisely because they carry
concrete tool knowledge. See [[project-web-hunting-agent-buildout]] and [[reference_oh_my_ctf_prior_art]].
