# Operator Inbox & Report Drafts

Two things that both precede a final report: asking a human a question without blocking,
and iterating on report text before it's attached to a finding.

## Operator inbox

Discord mirrors (via `bb_notify`/alert webhooks) are **outbound-only** — never treat Discord
as a reply channel. The Inbox is the only place an operator answer lives.

### bb_ask_operator

Persist a non-blocking question/blocker/review/notice. Record the returned ID, stop only the
dependent branch, and keep working on independent branches.

| Param | Type | Required | Notes |
|---|---|---|---|
| `subject` | string | yes | short, action-oriented |
| `message` | string | yes | exact context, decision needed, and consequence |
| `agent` | string | yes | your real agent identity |
| `kind` | enum | no, default `question` | `question\|blocker\|review\|notice` |
| `priority` | enum | no, default `normal` | `normal\|high\|urgent` |
| `program_id`, `finding_id` | integer | no | |
| `options` | array of `{label (required), description}` | no | two or three mutually exclusive quick replies |
| `recommended` | string | no | the recommended option's `label` |

```json
{"tool": "bb_ask_operator", "args": {
  "subject": "Self-registration gate unclear for acme.com",
  "message": "Program notes don't state whether creating test accounts is permitted. Need a yes/no before provisioning an attacker/victim pair for the IDOR hypothesis on /api/invoices.",
  "agent": "opencode",
  "program_id": 1,
  "kind": "blocker",
  "priority": "high",
  "options": [{"label": "Allow", "description": "Self-registration is permitted"}, {"label": "Deny", "description": "I'll supply test accounts manually"}],
  "recommended": "Allow"
}}
```

### bb_list_inbox

| Param | Type |
|---|---|
| `program_id` | integer |
| `agent` | string |
| `kind` | enum `question\|blocker\|review\|notice\|""` |
| `status` | enum `pending\|answered\|dismissed\|""` |
| `priority` | enum `normal\|high\|urgent\|""` |
| `limit` | integer, default `50` |

```json
{"tool": "bb_list_inbox", "args": {"program_id": 1, "status": "pending"}}
```

### bb_get_inbox_message

Use the ID returned by `bb_ask_operator`. Waiting does not resurrect a completed provider
session — a later session recovers the same answer with this call.

```json
{"tool": "bb_get_inbox_message", "args": {"id": "ibx_7f3a"}}
```

### bb_wait_for_operator

Use only when no independent work remains and the current turn should stay attached. On
timeout, checkpoint `awaiting_input` and recover later with `bb_get_inbox_message`.

| Param | Type | Required | Notes |
|---|---|---|---|
| `id` | string | yes | |
| `timeout_seconds` | integer | no, default `45`, max `55` | |
| `poll_interval_seconds` | number | no, default `2`, range `1-10` | |

```json
{"tool": "bb_wait_for_operator", "args": {"id": "ibx_7f3a", "timeout_seconds": 45}}
```

## Report drafts

Iterate on report text **before** it's promoted to a finding's canonical report (see
`bb_update_finding_path`/`bb_create_finding_path` in `findings.md`). Each `bb_create_draft`
auto-increments the version; the highest version number is always the latest.

### bb_list_drafts

```json
{"tool": "bb_list_drafts", "args": {"finding_id": 42}}
```

### bb_create_draft

| Param | Type | Required |
|---|---|---|
| `finding_id` | integer | yes |
| `title`, `summary`, `description`, `impact`, `poc`, `cwe` | string | no |
| `cvss` | number | no |

```json
{"tool": "bb_create_draft", "args": {
  "finding_id": 42, "title": "Missing authz on /api/admin/users",
  "summary": "Unauthenticated GET returns the full user table.",
  "impact": "Full user PII disclosure for every tenant.",
  "poc": "curl https://api.acme.com/api/admin/users",
  "cwe": "CWE-862", "cvss": 7.5
}}
```

### bb_get_draft

```json
{"tool": "bb_get_draft", "args": {"finding_id": 42, "version": 2}}
```

## Report quality feedback loop

### bb_get_report_exemplar

Full markdown, ratings, and feedback of one finding's report — learn exactly how the
operator prefers reports written.

```json
{"tool": "bb_get_report_exemplar", "args": {"finding_id": 108}}
```

### bb_get_report_feedback_guidance

Aggregated statistical summary: winning patterns, common complaints to avoid, top
exemplars.

| Param | Type |
|---|---|
| `bug_class` | string, optional, e.g. `SSRF` |
| `platform` | string, optional, e.g. `HackerOne` |

```json
{"tool": "bb_get_report_feedback_guidance", "args": {"bug_class": "IDOR", "platform": "HackerOne"}}
```

### bb_rate_report

Operator-side 1-5 star rating. A 5-star rating prompts for exemplar publication.

| Param | Type | Required |
|---|---|---|
| `finding_id` | integer | yes |
| `stars` | integer 1-5 | yes |
| `reason` | string | yes |
| `author` | string | no |
| `tags` | string[] | no — e.g. `sharp_impact`, `clean_poc`, `vague_impact`, `too_verbose` |
| `section_ratings` | object | no — per-section 1-5, e.g. `{"summary":5,"poc":4,"impact":5}` |

```json
{"tool": "bb_rate_report", "args": {"finding_id": 108, "stars": 5, "reason": "Crisp impact statement, minimal clean PoC, no fluff.", "tags": ["sharp_impact", "clean_poc"], "author": "operator"}}
```

### bb_list_rated_reports

| Param | Type |
|---|---|
| `ranking` | enum `top\|bottom\|all`, default `top` |
| `bug_class`, `platform` | string, optional |
| `limit` | integer, default `10` |

```json
{"tool": "bb_list_rated_reports", "args": {"ranking": "top", "bug_class": "IDOR", "limit": 10}}
```

### bb_publish_exemplar_blueprint

Operator action: sanitizes a 5-star report into an anonymized reference exemplar, saved to
`.opencode/agent-memory/report-writer/` so it syncs across repos safely.

```json
{"tool": "bb_publish_exemplar_blueprint", "args": {"finding_id": 108}}
```
