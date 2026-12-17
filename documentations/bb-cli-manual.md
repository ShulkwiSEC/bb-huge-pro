---
title: "bb CLI manual (for humans)"
tags:
  - CLI
  - Reference
  - Tooling
---

# bb CLI manual (for humans)
> Creaet symlink by `sudo ln -s /data/Work/bb-huge/.opencode/skills/bb-huge/scripts/bb.py /usr/bin/bb-huge` and `chmod +x /data/Work/bb-huge/.opencode/skills/bb-huge/scripts/bb.py`

The `bb` CLI talks to the bb-huge Portal. It is the supported way to read and mutate portal records (observations, hypotheses, findings, programs, work queue, inbox, evaluations, submissions) and to run recon pipelines and shared-script lookups. Direct HTTP or DB access is out of bounds.

Binary: `.opencode/skills/bb-huge/scripts/bb.py`. Run with `python3 .../bb.py` or symlink it onto your PATH as `bb`.

## Quick start

```bash
# Verify the portal is up
bb stats

# List programs
bb programs

# See the open queue for a program
bb work list --program 7
```

## Output modes

- Default (no flag): human-readable tables and key:value lines.
- `--json`: a single JSON object on stdout with `status`, `schema_version`, `data`, `warnings`, `next_steps`. Errors use the same envelope with an `error` object.
- `--fields a,b`: project the response to those keys (keeps output small).
- `--dry-run`: show the exact request (method, path, body) without changing state. Use before any first-time or destructive mutation.

## Commands

### Read

- `bb stats` — portal-wide counts.
- `bb programs` — registered programs (id, name, field, platform, scope).
- `bb list [--q ...] [--severity ...] [--status ...] [--agent ...]` — findings.
- `bb get <id>` — one finding in full.
- `bb work list --program <id> [--status ...]` — combined open observations + hypotheses + findings.
- `bb capabilities` — machine-readable inventory of every command (useful for agents and for checking what exists).

### Records

- `bb create --title ... --target ... [--severity ...] [--status ...] [--agent ...] [--platform ...] [--program-id ...] [--hypothesis-id ...] [--cwe ...] [--cvss ...] [--description ...] [--poc ...]`
- `bb status <id> <new_status>` — change a finding's status.
- `bb observation {list,show,create,update,promote} ...`
- `bb hypothesis {list,show,create,update,promote} ...`

### Coordination

- `bb inbox [list|answer] ...`
- `bb workspace sync --program <id>`
- `bb pipeline {start,resume,sync,status,query} ...` (alias `recon`)

### Knowledge

- `bb script {query,retrieve,rate,score} ...`
- `bb graph retrieve-method "<question>"`

### Gate

- `bb evaluation {run,show,list,history} ...`
- `bb submission prepare --finding <id> --draft <id>`

## Mutation safety

- Always `--dry-run` first on a mutation you have not done before.
- `bb` never submits externally. `submission prepare` only prepares a draft; external submission needs operator approval outside this tool.
- Claim a portal work item before dispatching a specialist; renew with the same owner; release only with the matching `claimed_by`.

## Error handling

Exit codes: 0 success, 2 invalid input, 3 not found, 4 auth/authz, 5 conflict, 75 portal unavailable, 1 other. In `--json` mode the error object also carries `category`, `retryable`, `safe_to_retry`, and `remediation`. Read those before retrying; a timeout after a write may be retryable but not safe to retry.

## Environment

- `BB_HUGE_URL` — portal base URL (default `http://127.0.0.1:5500`).
- `DEV_KEY` — dev key for the `X-Dev-Key` header.

Both are auto-loaded from the project-root `.env`.

## Common recipes

```bash
# Orient on a program
bb programs
bb work list --program 7

# Record a signal
bb observation create --program 7 --title "Unexpected role field" --priority hot

# Form and test a hypothesis
bb hypothesis create --program 7 --title "IDOR on /api/v2/files" --observation-id 42
bb hypothesis update 8 --status testing

# Promote a confirmed hypothesis
bb hypothesis promote 8 --program 7

# Gate a finding before reporting
bb evaluation run --hypothesis 9 --phase validation --facts-file facts.json

# Prepare (not submit) a report draft
bb submission prepare --finding 42 --draft 7
```

## See also

- Skill: `bb-cli` (agent-facing usage).
- Skill: `bb-huge` (hunting strategy and lifecycle).
- `documentations/hunter-guide.md` (end-to-end hunter workflow).
