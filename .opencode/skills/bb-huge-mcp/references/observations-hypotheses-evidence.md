# Observations, Hypotheses & Evidence

The staged pipeline: **Observation** (weak signal) → **Hypothesis** (stronger candidate) →
`confirmed` hypothesis → `bb_create_finding_path` (see `findings.md`). Keep at most three
active hypotheses at a time.

## bb_log_observation

Log a low-confidence signal without creating a full finding.

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `title` | string | yes | |
| `category` | enum | no, default `other` | `behavior\|auth\|access_control\|input_handling\|business_logic\|rate_limit\|recon\|other` |
| `confidence` | enum | no, default `medium` | `low\|medium\|high` — is it real? |
| `priority` | enum | no, default `warm` | `hot\|warm\|cold` — how worth-my-time, orders the triage queue |
| `summary` | string | no | |
| `rationale` | string | no | one line: why this priority — must survive between sessions |
| `source_tool` | string | no | |
| `status` | enum | no, default `open` | `open\|testing\|closed\|promoted` |
| `agent` | string | no | |
| `idempotency_key` | string | no, max 128 chars | reuse with same payload to retry safely |

```json
{"tool": "bb_log_observation", "args": {
  "program_id": 1,
  "title": "Admin API returns 200 with no session cookie",
  "category": "access_control",
  "confidence": "medium",
  "priority": "hot",
  "summary": "GET /api/admin/users from a fresh unauthenticated context returned the full user list.",
  "rationale": "No rate limit, no auth check observed — needs a control request before promoting",
  "source_tool": "curl",
  "agent": "opencode"
}}
```

## bb_update_observation

All fields optional besides `id`. Record the dead-end reason in `rationale` when setting
`status=closed`.

```json
{"tool": "bb_update_observation", "args": {"id": 42, "status": "closed", "rationale": "Re-tested: endpoint requires a valid session after all — initial request reused a stale cached response"}}
```

## bb_delete_observation

```json
{"tool": "bb_delete_observation", "args": {"id": 42}}
```

## bb_promote_observation

Convert an observation into a linked hypothesis once the signal becomes a serious candidate.

| Param | Type | Required | Notes |
|---|---|---|---|
| `id` | integer | yes | the observation id |
| `title` | string | no | |
| `weakness_hint` | string | no | |
| `cwe` | string | no | |
| `severity_hint` | enum | no | `critical\|high\|medium\|low\|informational` |
| `confidence` | enum | no | `low\|medium\|high` |
| `status` | enum | no | `open\|testing\|confirmed\|rejected\|duplicate\|promoted` |
| `attack_path` | string | no | |
| `impact_hypothesis` | string | no | |
| `agent` | string | no | |

```json
{"tool": "bb_promote_observation", "args": {
  "id": 42,
  "title": "Missing authz on /api/admin/users allows unauthenticated read",
  "weakness_hint": "Broken access control",
  "cwe": "CWE-862",
  "severity_hint": "high",
  "confidence": "high",
  "attack_path": "Unauthenticated GET /api/admin/users returns full user table"
}}
```

## bb_log_hypothesis

Log a stronger candidate directly (skip the observation stage when confidence is already
high), optionally linked to an existing observation via `observation_id`.

| Param | Type | Required |
|---|---|---|
| `program_id` | integer | yes |
| `title` | string | yes |
| `observation_id` | integer | no |
| `attack_path`, `impact_hypothesis`, `weakness_hint`, `cwe` | string | no |
| `severity_hint` | enum | no |
| `confidence` | enum | no, default `medium` |
| `status` | enum | no, default `open` |
| `agent` | string | no |

```json
{"tool": "bb_log_hypothesis", "args": {"program_id": 1, "title": "Checkout accepts negative quantity, crediting the account", "weakness_hint": "Business logic — missing server-side bound check", "severity_hint": "high"}}
```

## bb_update_hypothesis

Set `report_path` once the full report is written to a `.md` file in the program workspace —
`bb_create_finding_path(hypothesis_id=...)` inherits it automatically at promotion time, so
there is no separate "promote" call to remember.

| Param | Type | Required | Notes |
|---|---|---|---|
| `id` | integer | yes | |
| `status` | enum | no | `open\|testing\|confirmed\|rejected\|duplicate\|promoted` |
| `report_path` | string | no | path to the already-written `.md` file, relative to the program workspace |
| `title`, `attack_path`, `impact_hypothesis`, `weakness_hint`, `cwe`, `agent` | string | no | |
| `severity_hint` | enum | no | |
| `confidence` | enum | no | |

```json
{"tool": "bb_update_hypothesis", "args": {"id": 7, "status": "confirmed", "report_path": "findings/42-missing-authz-admin-users.md"}}
```

## bb_delete_hypothesis

```json
{"tool": "bb_delete_hypothesis", "args": {"id": 7}}
```

## bb_attach_http_pair

Structured HTTP request/response evidence, optionally linked to a finding, hypothesis, or
observation.

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `title`, `summary` | string | no | |
| `finding_id`, `hypothesis_id`, `observation_id` | integer | no — link to any/all | |
| `request_method`, `request_url` | string | no | |
| `request_headers`, `response_headers` | object | no | |
| `request_body_text`, `response_body_text` | string | no | |
| `response_status` | integer | no | |
| `account_label` | string | no | which identity made the request |
| `auth_type` | string | no | |
| `occurred_at` | string | no | ISO-8601 |
| `source_tool` | string | no | |

```json
{"tool": "bb_attach_http_pair", "args": {
  "program_id": 1, "hypothesis_id": 7,
  "title": "Unauthenticated admin list",
  "request_method": "GET", "request_url": "https://api.acme.com/api/admin/users",
  "request_headers": {"Accept": "application/json"},
  "response_status": 200,
  "response_headers": {"Content-Type": "application/json"},
  "response_body_text": "[{\"id\":1,\"email\":\"admin@acme.com\",...}]",
  "account_label": "unauthenticated",
  "source_tool": "curl"
}}
```

## bb_upload_attachment

| Param | Type | Required | Notes |
|---|---|---|---|
| `id` | integer | yes | finding id |
| `file_path` | string | yes | absolute or relative path on disk |
| `description` | string | no | |
| `media_type` | string | no | |
| `source_tool` | string | no | |
| `metadata` | object | no | e.g. `{"kind": "executable_poc", "executed": true}` |

```json
{"tool": "bb_upload_attachment", "args": {"id": 42, "file_path": "programs/acme/evidence/admin-list.png", "description": "Unauthenticated response screenshot", "metadata": {"kind": "screenshot"}}}
```

## bb_dump_attachments

Download a finding's already-uploaded artifacts to the workspace filesystem mirror (does
**not** generate the report body — that's the hand-authored `report_path` file).

| Param | Type | Required |
|---|---|---|
| `finding_id` | integer | yes |
| `output_dir` | string | no — default `programs/<workspace_slug>/findings/` |

```json
{"tool": "bb_dump_attachments", "args": {"finding_id": 42}}
```
