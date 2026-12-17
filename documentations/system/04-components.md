---
title: "04 — Components: the smallest units"
tags:
  - Architecture
---

# 04 — Components: the smallest units

The primitives everything else composes from: the data model, the packages that own it, the REST
surface, and the MCP tool catalog. Ground truth: `app/models.py`, `app/routes/`, `mcp_server.py`.

## Data model (`app/models.py`)

| Model | Owns / role |
|---|---|
| `Program` | A bug-bounty program: scope, rules, platform, `self_registration_allowed` gate, brief/context |
| `ReconEntry` | Recon rows (subdomains, params, credentials, tech) hanging off a Program |
| `Note` | Freeform notes owned by a Finding; missing parents are rejected and finding deletion cascades |
| `TargetContext` | Saved per-program agent context (`bb_save_context`/`bb_get_context`) |
| `WebhookConfig` | Discord/Telegram webhook config |
| `InboxMessage` | Operator questions/answers (the durable human-in-the-loop channel) |
| `Observation` | **Raw signal** — first stage of the pipeline; `category`, `status`, `confidence` |
| `Hypothesis` | **Candidate** — `weakness_hint`, `cwe`, `severity_hint`, `attack_path`, `impact_hypothesis`; back-refs Observation |
| `Finding` | Report unit with protected `lifecycle_state`; `field` selects the evidence profile; platform outcome is separate |
| `Asset` | A target asset; owned by a Program; owns Endpoints |
| `Endpoint` | Method+path+protocol under an Asset; `auth_required`, `discovered_by` |
| `CoverageCheck` | One endpoint/class/identity/variant test and its result/evidence |
| `Artifact` | Uploaded evidence attached to Observation/Hypothesis/Finding |
| `Credential` | Reusable API keys/secrets |
| `AuthSession` | Captured cookie/session, scoped to `(program, label)`; `active|expired|invalid` |
| `Identity` | One target account `(program, label)`; `email_ready→registered→verified→active→(expired|burned)` |
| `ReconJob` | A recon run; `running|completed|completed_with_errors|failed` |
| `ReportDraft` | Immutable canonical report version with content/policy/evidence hashes |
| `EvaluationTestRun` | Immutable observed execution used to derive eligible facts and attempt counts |
| `VulnerabilityEvaluation` | Immutable structured decision, reasons, profile, severity, and adversarial result |
| `VulnerabilityLifecycleEvent` | Append-only state/severity/platform activity with snapshot hashes |
| `RemediationRecord` / `RetestRecord` | Fix evidence and verification; pass resolves, failure reopens |
| `AlertRule` | Trigger→filter→delivery rule for notifications; `trigger_event`, `filter_expression`, `last_fired_at` |

Enum-like constants + Jinja color maps live alongside the models (`SEVERITIES`, `STATUSES`,
`OBSERVATION_STATUSES` = `open/testing/closed/promoted`, `HYPOTHESIS_STATUSES` =
`open/testing/confirmed/rejected/duplicate/promoted`, `IDENTITY_STATUSES`, `ASSET_KINDS`,
`RECON_CATEGORIES`, `WEBHOOK_EVENTS`, …).

`Observation` keeps `confidence` (is the signal real?) separate from `priority` and `rationale`
(is it worth testing next?).

## Packages (`app/`)

| Package | Owns | Must not own |
|---|---|---|
| `app/__init__.py` | `create_app()`, blueprint registration, `db.create_all()` + `run_migrations()`, sidebar `context_processor` | domain logic |
| `app/models.py` | The 19 models + enum constants + color maps | request/response handling |
| `app/migrations.py` | Hand-rolled **additive** migrations, run on every startup (no Alembic) | destructive schema changes |
| `app/routes/auth.py` | Dev-key login/logout, `login_required` for UI routes | API auth |
| `app/routes/api.py` (~2000 lines, ~45 endpoints) | The entire `/api/v1/*` REST API, `X-Dev-Key` gate at top | UI/session concerns |
| `app/routes/findings.py` | Web UI CRUD for findings (list/detail/form/upload/CSV) | REST/MCP surface |
| `app/routes/programs.py` | Web UI + logic for programs & nested entities (obs/hyp/evidence/assets/recon) | persistence schemas |
| `app/routes/settings.py` | Webhook config, note management | runtime sessions |
| `app/utils.py` | Upload validation, webhook dispatch on finding events | provider logic |
| `app/services/mailclient.py` | Disposable-email client (mail.tm/mail.gw) for identities | lifecycle |
| `app/services/vuln_eval.py` | Authoritative v2 evaluation, scope, report, severity, transition, remediation, and aggregation logic | provider-specific behavior |

Adding a column/table? Add a migration function in `app/migrations.py` — `db.create_all()` won't
alter existing tables.

## REST API surface (`app/routes/api.py`)
~45 endpoints under `/api/v1/...`, every one gated by the `X-Dev-Key` check at the top of the file.
This is the **only** surface `mcp_server.py` talks to. Families mirror the models: programs,
findings, observations, hypotheses, assets, endpoints, recon, identities/sessions/credentials,
inbox, drafts, alerts, config/brief/stats, work-items.

## MCP tool catalog (`mcp_server.py`) — ~77 tools
Every tool is a thin wrapper (`api_get/post/patch/put/delete` → REST). Grouped by noun:

- **Program/config:** `bb_list_programs`, `bb_get_program_brief`, `bb_create_program`, `bb_update_program`, `bb_get_config`, `bb_get_stats`, `bb_get_scope_history`, `bb_save_context`, `bb_get_context`
- **Pipeline:** `bb_log_observation`/`bb_update_observation`/`bb_delete_observation`/`bb_promote_observation`; `bb_log_hypothesis`/`bb_update_hypothesis`/`bb_delete_hypothesis`/`bb_promote_hypothesis`; `bb_create_finding`/`bb_get_finding`/`bb_list_findings`/`bb_update_finding`/`bb_update_status`/`bb_delete_finding`/`bb_bulk_update_status`
- **Surface:** `bb_add_asset`/`bb_batch_add_assets`/`bb_list_assets`/`bb_update_asset`/`bb_delete_asset`/`bb_bump_asset_version`; `bb_add_endpoint`/`bb_batch_add_endpoints`/`bb_list_endpoints`/`bb_search_endpoints`/`bb_update_endpoint`/`bb_delete_endpoint`; `bb_add_recon`/`bb_batch_add_recon`/`bb_get_recon_summary`/`bb_delete_recon`
- **Identity/auth:** `bb_provision_identity`, `bb_read_inbox`, `bb_add_identity`, `bb_list_identities`, `bb_get_identity`, `bb_update_identity`, `bb_delete_identity`; `bb_save_session`/`bb_get_session`/`bb_list_sessions`/`bb_update_session`/`bb_delete_session`; `bb_add_credential`/`bb_list_credentials`/`bb_delete_credential`
- **Evidence/drafts:** `bb_upload_attachment`, `bb_attach_http_pair`, `bb_create_draft`, `bb_get_draft`, `bb_list_drafts`
- **Evaluation/lifecycle:** `bb_record_test_run`, `bb_evaluate_vulnerability`, `bb_transition_vulnerability`, `bb_record_remediation`, `bb_record_retest`, `bb_get_executive_report`, `bb_record_platform_outcome`
- **Work/queue:** `bb_get_next_work_item`, `bb_claim_work_item`, `bb_release_work_item`, `bb_check_existing_work`, `bb_search_similar`
- **Inbox/alerts/notify:** `bb_ask_operator`, `bb_list_inbox`, `bb_get_inbox_message`; `bb_add_alert`/`bb_list_alerts`/`bb_update_alert`/`bb_delete_alert`; `bb_notify`; `bb_session_resume`

Contract: if `app/routes/api.py` changes shape, update the matching wrapper here. Logging goes to
`mcp_server.log` only. See [10-upgrading.md](10-upgrading.md) for adding a tool.

## CLI + scripts (`.opencode/skills/bb-huge/scripts/`)
Standalone helpers hitting the same `/api/v1` with `BB_HUGE_URL`/`DEV_KEY`: `bb.py` (main CLI),
`bb-init-workspace.py`, `bb-import-{endpoints,har,subdomains}.py`, `bb-dump-attachments.py`,
`bb-orchestrator-list-skills.py`, `bb-skill-examples.py`. UX for these is owned by
`ux-cli-architect` — see [14-ux-and-interfaces.md](14-ux-and-interfaces.md).
