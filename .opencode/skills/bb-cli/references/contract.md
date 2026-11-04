# bb CLI contract

Reference for the `bb` CLI envelope, error taxonomy, and exit codes. Load via the `bb-cli` skill.

## Success envelope

```json
{
  "status": "ok",
  "schema_version": "1.0",
  "data": { ... },
  "warnings": [],
  "next_steps": []
}
```

- `data` is the command result. With `--fields a,b`, `data` is projected to those keys before serialization.
- `warnings` is non-fatal conditions that change interpretation.
- `next_steps` is a list of suggested follow-up commands (strings).
- Empty results are success with an empty collection in `data`, never an error.

## Error envelope

```json
{
  "status": "error",
  "schema_version": "1.0",
  "error": {
    "code": "GRAPH_NOT_FOUND",
    "category": "not_found",
    "message": "knowledge graph not found at ...",
    "retryable": false,
    "safe_to_retry": true,
    "fix": "Run: memory/rebuild.sh",
    "transient": false,
    "remediation": [{"action": "inspect", "args": {"hint": "Run: memory/rebuild.sh"}}]
  }
}
```

- Printed on stdout in `--json` mode; human text goes to stderr.
- `category`: validation | authentication | authorization | not_found | conflict | precondition | rate_limit | timeout | partial_failure | internal.
- `retryable`: the condition may succeed after time, auth repair, or input repair.
- `safe_to_retry`: repeating the same invocation cannot create a duplicate or additional effect under the current idempotency contract. A timeout after a write may be retryable but not safe to retry.
- `fix`: one-line human remediation.
- `remediation`: structured list of constrained next actions with args.

## Error codes

| Code | Exit | Category | Meaning |
|---|---|---|---|
| INVALID_INPUT | 2 | validation | bad or missing argument |
| GRAPH_NOT_FOUND | 3 | not_found | knowledge graph missing |
| HTTP_ERROR (401) | 4 | authentication | bad dev key |
| HTTP_ERROR (403) | 4 | authorization | no permission |
| HTTP_ERROR (404) | 3 | not_found | record missing |
| HTTP_ERROR (409) | 5 | conflict | state conflict |
| HTTP_ERROR (429) | 1 | rate_limit | throttled |
| HTTP_ERROR (5xx) | 1 | internal | portal error |
| PORTAL_UNAVAILABLE | 75 | internal | cannot reach portal |
| CliError (other) | 1 | internal | see message |

## Exit codes

| Code | Meaning |
|---|---|
| 0 | success |
| 2 | invalid input / validation error |
| 3 | not found |
| 4 | authentication or authorization error |
| 5 | conflict |
| 75 | portal unavailable |
| 1 | other error |

Exit code and JSON `status` always agree.

## Mutation safety

- `--dry-run` prints the exact request (method, path, body) without changing state.
- Claims: claim a portal work item before dispatching a specialist; renew with the same owner; release only with the matching `claimed_by`.
- `bb` never submits externally. `submission prepare` prepares a draft only; external submission needs operator approval outside this tool.