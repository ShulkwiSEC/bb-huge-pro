# Alerts, Webhooks & OOB

Two unrelated concerns: alert rules push portal events outward (Discord/Slack/Telegram);
webhooks pull target-side callbacks inward for blind/async proof. Load the `webhook-oob`
skill before using the webhook tools — it owns endpoint isolation, callback attribution,
evidence preservation, and impact boundaries; this file is parameter reference only.

## Alert rules

### bb_add_alert

Fires when `trigger_event` matches and the optional `filter_expression` is satisfied.

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `name` | string | yes | |
| `trigger_event` | string | yes | `finding.created\|finding.confirmed\|finding.reported\|finding.rewarded\|finding.denied\|recon.added` |
| `webhook_url`, `discord_channel`, `slack_webhook_url`, `telegram_chat_id` | string | no — at least one destination | |
| `filter_expression` | string | no | JSON substring match against the event payload |
| `active` | boolean | no, default `true` | |

```json
{"tool": "bb_add_alert", "args": {"program_id": 1, "name": "Critical findings", "trigger_event": "finding.confirmed", "discord_channel": "#bb-acme", "filter_expression": "\"severity\":\"critical\""}}
```

### bb_list_alerts

Includes global rules.

```json
{"tool": "bb_list_alerts", "args": {"program_id": 1}}
```

### bb_update_alert

All fields optional besides `id`.

```json
{"tool": "bb_update_alert", "args": {"id": 2, "active": false}}
```

### bb_delete_alert

```json
{"tool": "bb_delete_alert", "args": {"id": 2}}
```

## Out-of-band webhooks

### bb_create_webhook

Create a durable, program-scoped webhook.site endpoint **before** testing blind, delayed,
stored/admin-view, or asynchronous behavior (XSS, SSRF, XXE, command injection, SSTI).
Returns a URL, email, and DNS endpoint; follow with `bb_generate_oob_payloads`.

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `created_by` | enum | yes | `opencode\|manual` |
| `label` | string | no | e.g. `"SSRF /api/fetch"` |
| `purpose` | enum | no, default `general` | `ssrf\|xss\|canary\|email\|general` |
| `finding_id` | integer | no | |

```json
{"tool": "bb_create_webhook", "args": {"program_id": 1, "created_by": "opencode", "label": "SSRF /api/fetch", "purpose": "ssrf"}}
```

### bb_list_webhooks

```json
{"tool": "bb_list_webhooks", "args": {"program_id": 1}}
```

### bb_generate_oob_payloads

Use a unique opaque `identifier` per parameter and attempt so later callbacks are
attributable back to the exact injection point.

| Param | Type | Required |
|---|---|---|
| `program_id` | integer | yes |
| `webhook_token` | string | yes |
| `kind` | enum | yes — `ssrf\|xss` |
| `identifier` | string | no — tracking ID for the callback |

```json
{"tool": "bb_generate_oob_payloads", "args": {"program_id": 1, "webhook_token": "wh_abc123", "kind": "ssrf", "identifier": "fetch-param-attempt-1"}}
```

### bb_refresh_webhook

Pull new callbacks from webhook.site into durable portal storage.

```json
{"tool": "bb_refresh_webhook", "args": {"program_id": 1, "webhook_id": 3}}
```

### bb_list_webhook_callbacks

```json
{"tool": "bb_list_webhook_callbacks", "args": {"program_id": 1, "webhook_id": 3}}
```

### bb_get_webhook_callback

Full headers, query, body, and raw callback evidence for one captured hit.

```json
{"tool": "bb_get_webhook_callback", "args": {"program_id": 1, "webhook_id": 3, "callback_id": 17}}
```
