# Work Queue & Browser Sessions

Two unrelated concerns that both gate multi-agent/authenticated work: claiming a record so
two subagents don't collide, and reusing a captured login so no subagent re-authenticates.

## Work queue (multi-agent orchestration)

### bb_get_next_work_item

Oldest unclaimed, ready item. `kind=triage` → observation ready to enrich/promote;
`kind=validate` → hypothesis ready for a validator subagent; `kind=report` → confirmed
finding ready for a report-writer subagent.

| Param | Type | Required |
|---|---|---|
| `kind` | enum | yes — `triage\|validate\|report` |
| `program_id` | integer | no |

```json
{"tool": "bb_get_next_work_item", "args": {"kind": "validate", "program_id": 1}}
```

### bb_claim_work_item

Atomic claim **before** dispatching a subagent. Calling again with the same `claimed_by`
renews the lease; a different owner gets a 409-style error.

| Param | Type | Required |
|---|---|---|
| `kind` | enum | yes |
| `id` | integer | yes |
| `claimed_by` | string | yes — the coordinator/subagent identifier |

```json
{"tool": "bb_claim_work_item", "args": {"kind": "validate", "id": 7, "claimed_by": "opencode:validator-run-14"}}
```

### bb_release_work_item

Release after failure/timeout. `claimed_by` must match the current owner.

```json
{"tool": "bb_release_work_item", "args": {"kind": "validate", "id": 7, "claimed_by": "opencode:validator-run-14"}}
```

## Browser sessions (authenticated testing)

### bb_save_session

Save/refresh a captured session for `(program_id, label)` — upserts. Call after extracting
cookies from a browser capture or a JSON login response.

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `label` | string | no, default `default` | e.g. `attacker`, `victim`, `admin` |
| `cookies` | object | no | name/value map |
| `headers` | object | no | auth-relevant headers (Authorization, CSRF token) |
| `browser_profile` | object | no | Playwright `storageState` JSON — enables full context restore without re-login |
| `auth_type` | enum | no | `cookie\|bearer\|custom_header\|mixed` |
| `base_url` | string | no | |
| `source` | string | no | `browser_capture\|api_capture\|har_import` |
| `captured_by` | string | no | |
| `expires_at` | string | no | |
| `notes` | string | no | |

```json
{"tool": "bb_save_session", "args": {
  "program_id": 1, "label": "attacker",
  "cookies": {"session_id": "s%3A7f...sig"},
  "headers": {"X-CSRF-Token": "a1b2c3"},
  "auth_type": "cookie", "base_url": "https://app.acme.com",
  "source": "browser_capture", "captured_by": "opencode"
}}
```

### bb_get_session

**Always call this before making an authenticated request from a subagent** — never handle
login yourself.

| Param | Type | Required |
|---|---|---|
| `program_id` | integer | yes |
| `label` | string | no, default `default` |

```json
{"tool": "bb_get_session", "args": {"program_id": 1, "label": "attacker"}}
```

### bb_list_sessions

| Param | Type | Required |
|---|---|---|
| `program_id` | integer | yes |
| `include_secret` | boolean | no — cookies/headers hidden unless true |

```json
{"tool": "bb_list_sessions", "args": {"program_id": 1}}
```

### bb_update_session

Mark `status=invalid` after a 401/redirect-to-login, then re-login and `bb_save_session`
under the same label.

| Param | Type |
|---|---|
| `id` | integer, required |
| `status` | enum `active\|expired\|invalid` |
| `cookies`, `headers`, `browser_profile` | object |
| `base_url`, `notes` | string |

```json
{"tool": "bb_update_session", "args": {"id": 3, "status": "invalid", "notes": "401 on /api/me — cookie expired"}}
```

### bb_delete_session

```json
{"tool": "bb_delete_session", "args": {"id": 3}}
```
