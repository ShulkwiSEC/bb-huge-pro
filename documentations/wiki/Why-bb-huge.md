# Why bb-huge

AI agents made bug bounty hunting faster. They also made three mistakes easy:

- **Going out of scope.** An agent happily scans a host the program never allowed.
- **Losing the thread.** A new chat starts from zero; yesterday's recon and lessons are gone.
- **Confident reports with no proof.** Fluent text, thin evidence, an N/A or a duplicate at the end.

bb-huge is the part **around** the agent that fixes those three things.

## Who it is for

Solo and small-team hunters who already use an AI coding agent (OpenCode, Claude Code, Codex), run three or more programs at
once, and are comfortable self-hosting a Python app.

## Who it is not for

- Anyone who wants a hosted click-to-hack service.
- Anyone who wants reports submitted without a human reading them.
- Anyone who wants to test targets without authorization. bb-huge is built to refuse that.

## What makes it different

Several tools do one of these things well. bb-huge puts them together around an agent:

| Need | What bb-huge does |
|---|---|
| Rules | Reads the program policy first; skips active tools unless scanning is explicitly allowed; obeys a stated rate limit |
| Scope | Checks every result row against scope and out-of-scope exclusions |
| Continuity | Checkpointed recon; one portal for programs, evidence, accounts and claims; a memory vault |
| Coordination | Agents claim work through the portal; the orchestrator never hunts |
| Proof | Detections need content proof; output is leads, not findings |
| Reporting | Pre-submission evaluation and platform-specific formatting |

See the full positioning in [documentations/launch/positioning.md](https://github.com/ShulkwiSEC/bb-huge-pro/blob/main/documentations/launch/positioning.md).
