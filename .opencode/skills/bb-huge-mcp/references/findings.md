# Findings & Collaboration

Findings are the final, platform-ready record. Don't call `bb_create_finding_path` cold —
a finding is promoted from a `confirmed` hypothesis (see
`observations-hypotheses-evidence.md`), not authored from scratch.

## bb_search_similar

Call **before** `bb_create_finding_path` to catch duplicates. All params optional, OR'd.

| Param | Type | Notes |
|---|---|---|
| `title` | string | keywords from the finding title |
| `target` | string | target domain or program name |
| `cwe` | string | e.g. `CWE-79` |
| `field` | enum | `web` \| `mobile` \| `binary` \| `source_code` \| `""` |

```json
{"tool": "bb_search_similar", "args": {"title": "IDOR invoice", "target": "api.acme.com", "cwe": "CWE-639"}}
```

## bb_check_existing_work

Broader duplicate/overlap check across findings **and** observations **and** hypotheses.
Use this one when you haven't decided which record type you're about to create.

| Param | Type |
|---|---|
| `program_id` | integer |
| `target` | string |
| `title` | string |
| `cwe` | string |
| `description` | string |
| `field` | enum `web\|mobile\|binary\|source_code\|""` |

```json
{"tool": "bb_check_existing_work", "args": {"program_id": 1, "target": "api.acme.com", "title": "price manipulation checkout"}}
```

## bb_list_findings

| Param | Type | Notes |
|---|---|---|
| `q` | string | search query |
| `severity` | enum | `critical\|high\|medium\|low\|informational\|""` |
| `status` | enum | `discovered\|debugging\|confirmed\|reported\|rewarded\|denied\|duplicate\|n/a\|""` |
| `field` | enum | `web\|mobile\|binary\|source_code\|""` |
| `agent` | string | |
| `tag` | string | filter by a single tag |
| `limit` | integer | default `20` |
| `offset` | integer | default `0` |

```json
{"tool": "bb_list_findings", "args": {"status": "confirmed", "severity": "high", "limit": 20, "offset": 0}}
```
Returns `id`, `title`, `severity`, `status`, `agent`, `target`, `report_path`, and the live
`report_content` read from that workspace file. Note: unlike most list tools in this server,
`bb_list_findings` has **no `program_id` filter** — it searches across every program, so
use `q`/`target`-style keywords (via `q`) if you need to narrow to one program's findings.

## bb_get_finding

| Param | Type | Required |
|---|---|---|
| `id` | integer | yes |

```json
{"tool": "bb_get_finding", "args": {"id": 42}}
```

## bb_create_finding_path

Promotes an **approved hypothesis** into a finding. There is no separate "promote" tool —
this *is* promotion when called with `hypothesis_id`. Write the full report to a `.md` file
in the program workspace **first**; `report_path` (or the hypothesis's own saved
`report_path`, set earlier via `bb_update_hypothesis`) becomes the single source of truth for
the report body. Programmatic discoveries must already have gone through
`bb_log_observation` → promotion → evaluation; `confirmed` status requires exact-draft
readiness (see `vulnerability-evaluation-lifecycle.md`).

| Param | Type | Required | Notes |
|---|---|---|---|---|
| `title` | string | yes | |
| `target` | string | yes | target domain or program name |
| `severity` | enum | yes | `critical\|high\|medium\|low\|informational` |
| `hypothesis_id` | integer | yes | the approved source hypothesis |
| `report_path` | string | conditional | required unless `hypothesis_id` already carries one |
| `program_id` | integer | no | |
| `field` | enum | no | default `web` |
| `agent` | enum | no | `gemini-cli\|opencode\|emmu\|manual\|other`, default `gemini-cli` — **set your real identity** |
| `status` | enum | no | default `discovered` |
| `cwe` | string | no | |
| `cvss` | number | no | 0–10 |
| `platform` | string | no | HackerOne, Bugcrowd, private... |
| `tags` | string[] | no | freeform, independent of `status` |
| `victory_message` | string | no | first-person technical account, <700 chars |

```json
{"tool": "bb_create_finding_path", "args": {
  "title": "Missing authz on /api/admin/users",
  "target": "api.acme.com",
  "severity": "high",
  "hypothesis_id": 7,
  "agent": "opencode",
  "cwe": "CWE-862",
  "victory_message": "Unauthenticated GET /api/admin/users returned the full user table with no session cookie; confirmed with a clean curl replay from an unauthenticated network."
}}
```

## bb_update_finding_path

Update any field on an existing finding. `report_path` replaces `description`/`poc` as the
report-body source of truth — pass it to point (or re-point) at an updated workspace file;
the old file is left untouched. `canonical` carries the complete immutable vuln-eval-2 report
contract (set by the evaluator, not hand-authored).

| Param | Type | Notes |
|---|---|---|
| `id` | integer | required |
| `title`, `target`, `platform`, `cwe` | string | |
| `severity` | enum | `critical\|high\|medium\|low\|informational` |
| `field` | enum | `web\|mobile\|binary\|source_code` |
| `status` | enum | finding status enum |
| `cvss` | number | |
| `report_path` | string | |
| `tags` | string[] | **replaces the entire list** |
| `add_tags` / `remove_tags` | string[] | prefer these to change one tag without reading current set |
| `victory_message` | string | |
| `agent` | string | |
| `canonical` | object | immutable vuln-eval-2 contract |
| `schema_version`, `ruleset_version`, `lifecycle_version`, `manifest_version`, `evidence_profile_version` | string | version pins |

```json
{"tool": "bb_update_finding_path", "args": {"id": 42, "add_tags": ["confirmed-valid"], "report_path": "findings/42-missing-authz-admin-users.md"}}
```

## bb_update_status

Fast path for just the status field. **Record `resolution_code` when rejecting** (denied/
duplicate/n-a) so future similar findings get a warning.

| Param | Type | Required | Notes |
|---|---|---|---|
| `id` | integer | yes | |
| `status` | enum | yes | `discovered\|debugging\|confirmed\|reported\|rewarded\|denied\|duplicate\|n/a` |
| `resolution_code` | enum | on reject | `duplicate\|no_impact\|out_of_scope\|informational\|not_reproducible\|known_issue\|other` |
| `resolution_note` | string | no | free-text detail |
| `report_draft_id` | integer | no | exact draft to evaluate when confirming |

```json
{"tool": "bb_update_status", "args": {"id": 42, "status": "denied", "resolution_code": "out_of_scope", "resolution_note": "Asset removed from scope on 2026-10-01"}}
```

## bb_bulk_update_status

| Param | Type | Required |
|---|---|---|
| `ids` | integer[] | yes |
| `status` | enum (finding status) | yes |

```json
{"tool": "bb_bulk_update_status", "args": {"ids": [12, 13, 14], "status": "duplicate"}}
```

## bb_delete_finding

```json
{"tool": "bb_delete_finding", "args": {"id": 42}}
```
Use sparingly — prefer `status=denied` with a `resolution_code` over deletion.

## bb_get_stats

| Param | Type |
|---|---|
| `field` | enum `binary\|mobile\|source_code\|web` (optional filter) |

```json
{"tool": "bb_get_stats", "args": {"field": "web"}}
```
Returns totals by severity, status, agent, and field.

## bb_add_note

Add a note **without overwriting any field** — use for progress, dead ends, partial results.

| Param | Type | Required |
|---|---|---|
| `id` | integer (finding id) | yes |
| `content` | string (markdown) | yes |
| `agent` | string | no, defaults to `manual` — set your real identity |

```json
{"tool": "bb_add_note", "args": {"id": 42, "content": "Retried with a fresh session; still unauthenticated 200.", "agent": "opencode"}}
```

## bb_delete_note

```json
{"tool": "bb_delete_note", "args": {"id": 9}}
```

## bb_notify

Send a notification to configured webhooks (Discord/Telegram). Use for important discoveries,
not routine status noise.

| Param | Type | Required | Notes |
|---|---|---|---|
| `event` | string | no, default `finding.created` | |
| `payload` | object | yes | the object itself is required; schema doesn't mark sub-fields required |
| `payload.title` | string | no | |
| `payload.message` | string | no | send one anyway — it's the body the webhook renders |

```json
{"tool": "bb_notify", "args": {"event": "finding.confirmed", "payload": {"title": "High: Missing authz", "message": "Confirmed unauthenticated admin read on api.acme.com"}}}
```
