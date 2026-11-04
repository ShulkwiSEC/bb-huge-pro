---
name: bb-cli
description: Use when an agent needs to read or mutate bb-huge Portal records (observations, hypotheses, findings, programs, work queue, inbox, evaluations, submissions) or run recon pipelines and shared-script lookups via the `bb` CLI. Covers command discovery, the JSON contract, error recovery, and mutation safety. Not for hunting strategy (see bb-huge) or report authoring (see report-writing).
---

# bb-cli

The `bb` CLI is the agent-facing interface to the bb-huge Portal. It is the only supported way for an agent to read or mutate portal records; direct HTTP or DB access is out of bounds.

## Goal

Move a portal record from one state to another, or read one, with an unambiguous result and a recoverable failure. Every call returns a versioned JSON envelope on stdout; nothing is silent.

## Done when

- The command exited 0 and the envelope `status` is `ok`.
- For a mutation: the returned record reflects the requested change, and (when evidence is involved) the evidence pointer is recorded.
- For a failure: the envelope's `error.code`, `category`, `retryable`, `safe_to_retry`, and `remediation` were read and acted on rather than retried blindly.

## Discovery (progressive)

1. `bb capabilities --json` — compact inventory of every command, its purpose, use/avoid conditions, effects, and examples. Load this first; it is ~2 KB.
2. `bb <command> --help` — full argument contract for one command.
3. `bb <command> ... --json` — execute.

Do not memorize the command list; re-run `capabilities` when unsure. It is the single source of truth and is generated from the same registry as `--help`.

## Command groups

| Group | Commands | Effect |
|---|---|---|
| read | stats, programs, list, get, work, capabilities | read-only |
| records | create, status, observation, hypothesis | mutate |
| coordination | inbox, workspace, pipeline (recon) | mutate |
| knowledge | script, graph | read-only (script rate is a mutate) |
| gate | evaluation, submission | mutate |

Task-oriented names: `work list` returns the combined open queue for a program; `observation`/`hypothesis` manage the signal and hypothesis lifecycle; `evaluation run` is the vuln-eval gate; `submission prepare` prepares a draft without external submission.

## JSON contract

Success (stdout, exit 0):
```json
{"status":"ok","schema_version":"1.0","data":{...},"warnings":[],"next_steps":[]}
```

Error (stdout, non-zero exit):
```json
{"status":"error","schema_version":"1.0","error":{"code":"...","category":"...","message":"...","retryable":false,"safe_to_retry":true,"fix":"...","transient":false,"remediation":[...]}}
```

Rules:
- One JSON object on stdout. Logs and human text go to stderr.
- Exit code and `status` always agree.
- Empty results are success with an empty collection, not an error.
- `--fields a,b` projects the response before serialization (use to keep output small).

## Error recovery

| Exit | Category | Meaning | Action |
|---|---|---|---|
| 0 | — | success | proceed |
| 2 | validation | bad input | fix args, do not retry unchanged |
| 3 | not_found | missing record/index | check id; for GRAPH_NOT_FOUND run `memory/rebuild.sh` |
| 4 | auth/authz | bad key or permission | check DEV_KEY / program access |
| 5 | conflict | state conflict (e.g. duplicate, wrong status) | re-read the record, reconcile |
| 75 | internal | portal unreachable | retry after checking BASE_URL |
| 1 | internal | other | read `error.message` and `remediation` |

Read `retryable` and `safe_to_retry` before retrying. A timeout after a write may be retryable but not safe to retry — re-read the record first.

## Mutation safety

- `--dry-run` shows the exact request (method, path, body) without changing state. Use it before any first-time mutation or any destructive one.
- `bb` never submits externally; `submission prepare` only prepares a draft. External submission requires operator approval outside this tool.
- Claims: claim a portal work item before dispatching a specialist; renew with the same owner; release only with the matching `claimed_by`. See orchestration rules.

## Common recipes

```bash
# Orient
bb programs --json
bb work list --program 7 --json

# Record a signal
bb observation create --program 7 --title "..." --priority hot --json

# Form and test a hypothesis
bb hypothesis create --program 7 --title "..." --observation-id 42 --json
bb hypothesis update 8 --status testing --json

# Promote a confirmed hypothesis
bb hypothesis promote 8 --program 7 --json

# Gate a finding
bb evaluation run --hypothesis 9 --phase validation --facts-file facts.json --json

# Prepare (not submit) a report draft
bb submission prepare --finding 42 --draft 7 --json
```

## References

- `references/contract.md` — full envelope schema, error taxonomy, exit codes.
- `references/recipes.md` — extended recipes and field-by-field notes.

## Do not

- Do not call the portal HTTP API directly; use `bb`.
- Do not retry a failed mutation without checking `safe_to_retry`.
- Do not treat scanner output as a finding; `bb create` is for confirmed records only.
- Do not submit externally from this tool.