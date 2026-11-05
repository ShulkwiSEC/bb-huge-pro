# Programs & Scope

A program is the top-level container: one bug-bounty engagement, its scope, and every record
under it. Almost every other tool takes a `program_id` from here.

## bb_list_programs

No parameters.

```json
{"tool": "bb_list_programs", "args": {}}
```
Returns every program with stats.

## bb_create_program

| Param | Type | Required | Notes |
|---|---|---|---|
| `name` | string | yes | e.g. "Acme Corp" |
| `field` | enum | no | `web\|mobile\|binary\|source_code` |
| `platform` | string | no | HackerOne, Bugcrowd, Intigriti, private... |
| `program_url` | string | no | |
| `summary` | string | no | short summary |
| `notes` | string | no | general notes |
| `scope_in` | string | no | in-scope rules, Markdown |
| `scope_out` | string | no | out-of-scope rules, Markdown |
| `tech_stack` | string | no | **JSON array as a string**, e.g. `"[\"Python\",\"Flask\"]"` |
| `workspace_slug` | string | no | immutable; pattern `^[a-z0-9]+(?:-[a-z0-9]+)*$`; generated from `name` if omitted |

```json
{"tool": "bb_create_program", "args": {
  "name": "Acme Corp",
  "field": "web",
  "platform": "HackerOne",
  "program_url": "https://hackerone.com/acme",
  "summary": "SaaS billing platform, public bug bounty",
  "scope_in": "*.acme.com\napi.acme.com",
  "scope_out": "staging.acme.com (explicitly excluded)",
  "tech_stack": "[\"Python\",\"Flask\",\"Postgres\"]"
}}
```

## bb_update_program

Same shape as create, plus `id` (required) and `active`/`logo_url`. All fields optional
besides `id` — only send what changed.

```json
{"tool": "bb_update_program", "args": {"id": 1, "active": false, "notes": "Program paused by operator 2026-11-01"}}
```

## bb_delete_program

Cascades — deletes every asset, endpoint, observation, hypothesis, and finding under it.

```json
{"tool": "bb_delete_program", "args": {"id": 1}}
```

## bb_get_program_brief

**Start every session here.** Compact briefing: scope, saved context, recent findings,
recent recon, open observations, open hypotheses, and policy-gated `recommended_next_actions`.

| Param | Type | Required |
|---|---|---|
| `program_id` | integer | yes |

```json
{"tool": "bb_get_program_brief", "args": {"program_id": 1}}
```

## bb_get_context / bb_save_context

Pre-hunt Q&A persistence — ask the operator once, never again.

```json
{"tool": "bb_get_context", "args": {"program_id": 1}}
```
```json
{"tool": "bb_save_context", "args": {"program_id": 1, "data": {
  "self_registration_allowed": true,
  "preferred_test_window": "weekdays 09:00-18:00 UTC",
  "rate_limit_notes": "max 5 req/s on /api/*"
}}}
```
`data` is a freeform key-value object — whatever the pre-hunt questionnaire collected.

## bb_get_scope_history

Every asset with version numbers and deprecation info — the scope-change timeline.

```json
{"tool": "bb_get_scope_history", "args": {"program_id": 1}}
```

## bb_get_config

No parameters. Call at session start to discover runtime features.

```json
{"tool": "bb_get_config", "args": {}}
```
Returns default agent, feature flags, version.
