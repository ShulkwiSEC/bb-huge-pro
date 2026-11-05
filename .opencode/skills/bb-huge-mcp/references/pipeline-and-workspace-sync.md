# Pipeline & Workspace Sync

Recon automation (deterministic, resumable scan runs across the whole program scope) and
keeping the on-disk workspace mirror in sync with the Portal database.

## bb_session_resume

Call at the start of every session to pick up where you left off.

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `since` | string | yes | ISO-8601, e.g. `2026-06-18T00:00:00` |

```json
{"tool": "bb_session_resume", "args": {"program_id": 1, "since": "2026-11-04T00:00:00"}}
```
Returns a diff bundle: new findings, updated findings, new observations, new hypotheses,
new recon entries.

## bb_sync_workspace

Regenerate the DB-authoritative, agent-readable workspace mirror
(`observations/`, `hypotheses/`, `findings/` as `*.generated.md`, plus `surface/*.json`).
Read those files instead of re-fetching — they're overwritten on each sync.

| Param | Type | Required |
|---|---|---|
| `program_id` | integer | yes |

```json
{"tool": "bb_sync_workspace", "args": {"program_id": 1}}
```
Returns a `report_drift` list: hand-written `findings/<id>-<slug>.md` copies whose title no
longer matches the portal record (`stale`), or `confirmed`/`reported`/`rewarded` findings
with no hand report yet (`missing`). Reconcile every listed path.

## Pipeline runs (deterministic recon)

### bb_start_pipeline

Start or attach to a resumable recon run across every domain/URL in program scope.

| Param | Type | Required |
|---|---|---|
| `program_id` | integer | yes |
| `workflow` | array of objects | no — custom stage list; omit for the default pipeline |

```json
{"tool": "bb_start_pipeline", "args": {"program_id": 1}}
```

### bb_get_pipeline

Authoritative filesystem state manifest for a run.

```json
{"tool": "bb_get_pipeline", "args": {"program_id": 1, "run_id": "run_2026-11-05_0001"}}
```

### bb_control_pipeline

Run or skip the next checkpoint, stop safely, or kill.

| Param | Type | Required |
|---|---|---|
| `program_id` | integer | yes |
| `run_id` | string | yes |
| `action` | enum | yes — `run\|skip\|stop\|kill` |
| `stage` | string | no |

```json
{"tool": "bb_control_pipeline", "args": {"program_id": 1, "run_id": "run_2026-11-05_0001", "action": "run", "stage": "subdomain_enum"}}
```

### bb_resume_pipeline

Resume an interrupted run from its last committed work unit.

```json
{"tool": "bb_resume_pipeline", "args": {"program_id": 1, "run_id": "run_2026-11-05_0001"}}
```

### bb_sync_pipeline

Synchronize committed pipeline artifacts with portal records and generated workspace
mirrors.

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `run_id` | string | yes | |
| `direction` | enum | no, default `both` | `push\|pull\|both` |

```json
{"tool": "bb_sync_pipeline", "args": {"program_id": 1, "run_id": "run_2026-11-05_0001", "direction": "both"}}
```
