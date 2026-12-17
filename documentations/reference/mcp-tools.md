---
title: All 121 Portal MCP Tools
description: Live searchable catalog of all 121 BB-Huge Pro portal MCP tools extracted directly from mcp_server.py.
tags:
  - MCP
  - Reference
---

# All 121 Portal MCP Tools

!!! info "Live from `mcp_server.py`"
    Every tool name, summary, and parameter signature below is extracted automatically via AST from `mcp_server.py` on every build (121 tools across 9 categories). Use the top search bar (++slash++) to jump to any tool.

## Programs & Briefs (6)

| Tool | Parameters (`*` required) | Purpose |
|---|---|---|
| `bb_get_stats` | `field` | Get overall statistics: totals by severity, status, agent, and field. |
| `bb_create_program` | `name*`, `workspace_slug`, `platform`, `program_url`, `scope_in`, `scope_out` *+4 more* | Create a new bug bounty program entry with scope and platform info. If scope_in has bare root hosts, one Asset per root is auto-seeded once (empty inventory only) — add precise assets after with bb_add_asset/bb_batch_add_assets rather than re-pasting scope text. |
| `bb_list_programs` | — | List all bug bounty programs with their stats. |
| `bb_get_program_brief` | `program_id*` | Get a compact briefing for a program: scope, saved context, recent findings, recent recon, open observations, open hypotheses, and recommended_next_actions (policy-gated Smart Tips derived from the recon mirror files). |
| `bb_update_program` | `id*`, `name`, `platform`, `program_url`, `logo_url`, `scope_in` *+6 more* | Update an existing program's fields (name, platform, scope, etc.). |
| `bb_delete_program` | `id*` | Delete a program and all its associated records (cascade). |

## Recon, Assets & Scope (24)

| Tool | Parameters (`*` required) | Purpose |
|---|---|---|
| `bb_add_recon` | `program_id*`, `category`, `value*`, `notes`, `source` | Add a recon entry (subdomain, endpoint, technology, parameter, etc.) to a program. |
| `bb_list_assets` | `program_id*`, `kind` | List assets (domains, subdomains, API hosts, etc.) for a program — the asset inventory (what has actually been found/added), not the bounty scope text (scope_in/scope_out on the program). Also mirrored read-only to programs/<slug>/assets.generated.txt. |
| `bb_add_asset` | `program_id*`, `kind*`, `identifier*`, `environment`, `notes`, `active` | Add an asset (domain, subdomain, API host, etc.) to a program's asset inventory — a validated hostname/identifier, not raw scope text. Mirrored shortly after into programs/<slug>/assets.generated.txt. |
| `bb_update_asset` | `id*`, `kind`, `identifier`, `environment`, `notes`, `active` | Update an existing asset's fields. |
| `bb_delete_asset` | `id*` | Delete an asset and all its associated endpoints. |
| `bb_list_endpoints` | `asset_id*`, `method` | List endpoints under an asset (API routes, web paths, etc.). |
| `bb_add_endpoint` | `asset_id*`, `method*`, `path*`, `protocol`, `content_type`, `auth_required` *+2 more* | Add an endpoint (URL path, API route) under an asset. |
| `bb_update_endpoint` | `id*`, `method`, `path`, `protocol`, `content_type`, `auth_required` *+2 more* | Update an existing endpoint's fields. |
| `bb_delete_endpoint` | `id*` | Delete an endpoint. |
| `bb_delete_recon` | `id*` | Delete a recon entry. |
| `bb_batch_add_assets` | `program_id*`, `assets`, `text` | Batch-create multiple assets under a program's asset inventory in one call. Use instead of multiple bb_add_asset calls when bulk-importing recon results or seeding the initial inventory — this is the asset table, not the program's scope_in/scope_out text. Give either `assets` (typed objects) or `text` (a plain host-per-line block, '#' comments allowed, same shape as assets.generated.txt — for pasting a scope-like list straight in); kind is inferred (subdomain if it has >1 dot, else domain). |
| `bb_get_scope_history` | `program_id*` | Get all assets with version numbers and deprecation info. Shows scope change history. |
| `bb_bump_asset_version` | `program_id*`, `deprecate_ids`, `new_version` | Increment version counter for all active assets in a program. Use when scope changes. |
| `bb_batch_add_recon` | `program_id*`, `entries*` | Bulk-import recon entries (subdomains, params, tech, etc.) from external tool output in one call. Skips entries that duplicate an existing (program_id, category, value) row instead of erroring. Use instead of many bb_add_recon calls. |
| `bb_start_pipeline` | `program_id*`, `workflow` | Start or attach to deterministic resumable recon runs for every domain and URL in the program scope. |
| `bb_get_recon_dossier` | `program_id*`, `live`, `flag` | Compact per-host recon dossier (live/status/server/tech/IP/CDN/open ports/flags/screenshot). Read this before probing hosts yourself. |
| `bb_resume_pipeline` | `program_id*`, `run_id*` | Resume an interrupted pipeline from its last committed work unit. |
| `bb_get_pipeline` | `program_id*`, `run_id*` | Get the authoritative filesystem state manifest for a pipeline run. |
| `bb_sync_pipeline` | `program_id*`, `run_id*`, `direction` | Synchronize committed pipeline artifacts with portal records and generated workspace mirrors. |
| `bb_control_pipeline` | `program_id*`, `run_id*`, `action*`, `stage` | Run or skip the next checkpoint, pause (alias stop) safely, resume a parked run, or kill a pipeline run. Queued runs can be paused or killed too. |
| `bb_batch_add_endpoints` | `program_id*`, `default_asset_kind`, `endpoints*` | Bulk-import endpoints from external tool output (katana/gau/waybackurls-style URL lists) in one call. Auto-creates the parent Asset by identifier (hostname) if it does not already exist. Skips entries that duplicate an existing (asset, method, path) row. Use instead of many bb_add_endpoint calls. |
| `bb_search_endpoints` | `program_id*`, `q`, `method`, `limit`, `offset` | Search endpoints across every asset in a program (path substring + optional method filter), bounded by limit/offset. Use this instead of dumping the full endpoint table — always filter/paginate on large recon datasets. |
| `bb_get_recon_summary` | `program_id*` | Counts only (recon by category, assets by kind, endpoints by method) for a program — the shape of the haystack. Call this before deciding what to search for, instead of listing everything. |
| `bb_recon_cve_lookup` | `program_id*`, `tech`, `version`, `recon_entry_id` | On-demand NVD CVE lookup for a fingerprinted technology + version (or an existing recon entry). A manual tool for the agent to run per hit, not an automatic scanner. |

## Observations, Hypotheses & Claims (8)

| Tool | Parameters (`*` required) | Purpose |
|---|---|---|
| `bb_log_observation` | `program_id*`, `title*`, `idempotency_key`, `summary`, `category`, `status` *+5 more* | Log a low-confidence signal or odd behavior under a program without creating a full finding yet. |
| `bb_log_hypothesis` | `program_id*`, `observation_id`, `title*`, `weakness_hint`, `cwe`, `severity_hint` *+5 more* | Log a stronger candidate vulnerability under a program before promoting it to a full finding. |
| `bb_promote_observation` | `id*`, `title`, `weakness_hint`, `cwe`, `severity_hint`, `attack_path` *+4 more* | Promote an observation into a linked hypothesis when the signal becomes a serious candidate bug. |
| `bb_update_observation` | `id*`, `title`, `summary`, `category`, `status`, `agent` *+4 more* | Update an existing observation's fields. |
| `bb_delete_observation` | `id*` | Delete an observation. |
| `bb_update_hypothesis` | `id*`, `title`, `weakness_hint`, `cwe`, `severity_hint`, `attack_path` *+5 more* | Update an existing hypothesis's fields. Set report_path once the full report has been written to a .md file in the program workspace — bb_create_finding_path(hypothesis_id=...) inherits it automatically at promotion time, with no separate promote step. |
| `bb_delete_hypothesis` | `id*` | Delete a hypothesis. |
| `bb_claim_work_item` | `kind*`, `id*`, `claimed_by*` | Atomically claim a work item before dispatching a subagent. Calling it again with the same claimed_by renews the lease; another owner receives a 409-style error. |

## Findings & Evidence (10)

| Tool | Parameters (`*` required) | Purpose |
|---|---|---|
| `bb_create_finding_path` | `title*`, `target*`, `program_id`, `platform`, `severity*`, `status` *+8 more* | Create an unconfirmed draft from a currently approved hypothesis; never retry a rejected promotion here. Write the full report to a .md file in the program workspace FIRST (see the Filesystem mirror rule), then pass its path as report_path — that file becomes the single source of truth for the report body. Passing hypothesis_id with no report_path inherits the hypothesis's own report_path (set via bb_update_hypothesis), which is how promotion now works — there is no separate promote tool. Programmatic discoveries must first use bb_log_observation, promotion, and evaluation; confirmed status requires exact-draft readiness. |
| `bb_list_findings` | `q`, `severity`, `status`, `agent`, `field`, `tag` *+2 more* | List findings with optional filters. Returns id, title, severity, status, agent, target, report_path, and the live report_content read from that workspace file (if set). |
| `bb_get_finding` | `id*` | Get full details of a finding by id, including report_path and the live report_content read from that workspace file (if set). |
| `bb_update_finding_path` | `id*`, `title`, `target`, `platform`, `severity`, `status` *+15 more* | Update any fields of an existing finding. report_path replaces description/poc as the report body source of truth — pass it to point (or re-point) the finding at an updated workspace .md file; the previous file is left untouched. |
| `bb_delete_finding` | `id*` | Permanently delete a finding by id. |
| `bb_upload_attachment` | `id*`, `file_path*`, `metadata`, `description`, `media_type`, `source_tool` | Upload a file as an attachment to an existing finding. |
| `bb_dump_attachments` | `finding_id*`, `output_dir` | Download a finding's uploaded artifact files (media, attachments) to the program workspace filesystem mirror. The report body itself is report-writer's hand-authored report_path file, not generated here — this tool only recovers already-uploaded binary artifacts. |
| `bb_add_note` | `id*`, `content*`, `agent` | Add a note/comment to an existing finding without overwriting any field. Use this to log progress, dead ends, or partial findings. |
| `bb_attach_http_pair` | `program_id*`, `finding_id`, `hypothesis_id`, `observation_id`, `title`, `summary` *+11 more* | Attach a structured HTTP request/response evidence record to a program and optionally link it to a finding, hypothesis, or observation. |
| `bb_delete_note` | `id*` | Delete a note from a finding. |

## Knowledge, Graph & Memory (12)

| Tool | Parameters (`*` required) | Purpose |
|---|---|---|
| `bb_knowledge_status` | — | Read-only summary of knowledge graph freshness, pending reviews, and program sync totals. The portal shows program details. |
| `bb_knowledge_search` | `query*`, `scope`, `limit`, `as_of` | Search approved knowledge using a scoped credential. Use scope=builder for a GraphRAG Builder source grant. |
| `bb_knowledge` | `action*`, `query`, `limit`, `name`, `content`, `kind` *+4 more* | Shared reviewed knowledge. search: approved facts, each with a source (skill:NAME points to a skill; use read with name and line for that section). locate-neutral resolves a reviewed neutral citation. Also submit, remember, job, context. |
| `bb_get_context` | `program_id*` | Retrieve pre-hunt context / Q&A data for a program. Call this at the start of a session to see if the user has already answered the pre-hunt questionnaire. |
| `bb_save_context` | `program_id*`, `data*` | Save pre-hunt context / Q&A answers for a program. Use this after the questioning phase to persist the user's responses so they are never asked again. |
| `bb_graph_query` | `program_id*`, `mode`, `ref`, `direction`, `depth`, `limit` *+16 more* | Query the program hunt graph, a typed knowledge graph. Nodes are hosts, endpoints, data fields (uuid, username...), identities, techniques, outcomes, hypotheses, findings, webhooks and evidence. Edges are typed directional facts with props, confidence and derivation (observed, inferred, human, structural); inferred facts are drawn dashed amber in the UI. FOR ATTACK PATHS START WITH mode=chains: it returns cross-endpoint and cross-host data-flow chains (what one endpoint leaks that the next one requires), best first, as compact text ending in an outcome. Inferred hops are guesses: replay the cited HTTP pair before reporting, then record the verdict with bb_graph_record_learning relation_review on the hop's relationship id. mode=ontology lists every predicate with its domain, range and props. Default mode=neighbors: give ref (e.g. 'host:api.example.com' or a unique substring) with direction out\|in\|both for neighbours, or 'lineage' for the path back to the root; narrow with predicate (any case, comma list), derivation, min_confidence, typed_only (drop wiki links), as_of (ISO time) and include_invalid (retired facts). Typed predicates: `ACCEPTS_PARAM`, `RETURNS_FIELD`, `REQUIRES_PARAM`, `LEAKS_FIELD_FROM_INPUT`, `SATISFIES_REQUIRED_PARAM`, `ENABLES_CROSS_HOST_CHAIN`, `ENABLES_CHAIN_STEP`, `COMPLETES_ATTACK_CHAIN`, `USES_TECHNIQUE`, `HAS_IMPACT`, `BACKS`, `SHARES_MECHANISM_WITH`, `EVIDENCES`, `EXERCISED`, `AUTHENTICATES_TO`. Ambiguous substring queries return candidates without choosing one; select a candidate explicitly. Set rebuild=true to regenerate from workspace files + portal first. Prefer this over grepping recon/*.jsonl to correlate entities. |
| `bb_graph_source_records` | `program_id*`, `path*`, `offset`, `limit` | Read a bounded page of redacted rows/lines from one recon artifact in the specified program. Use this when bb_graph_query points to a source artifact or recon_record, especially for large historical URL exports. A record ref is returned only when that row is persisted in the graph; otherwise cite its source location. Raw HTTP bodies, JavaScript bundle files, and binary captures are not previewed. Offsets are zero-based source lines/records; limit is capped at 100. |
| `bb_graph_review_queue` | `program_id*`, `offset`, `limit` | List a bounded page of program-scoped inferred graph relationships that still have review_status=needs_review (this includes quarantined edges that violate the predicate registry; details.schema_violation says why). Each edge carries its typed predicate, props, confidence and a one-sentence fact. Inspect the reason/evidence, compare both endpoint nodes with bb_graph_query or bb_graph_source_records, then record correct/incorrect/corrected feedback with bb_graph_record_learning. Human review never rewrites the original source claim. |
| `bb_graph_unlinked_nodes` | `program_id*`, `offset`, `limit` | List program-scoped graph nodes without any live semantic (typed) relationship; structural and provenance links such as contains, supports and mentions_host do not count. Each node lists `expected` predicates that would connect it. Treat these as possible linkage gaps, not errors or proof that two records are related. Inspect the source with bb_graph_query/bb_graph_source_records and add a link only when its evidence supports it. Pagination defaults to 100 and caps at 200. |
| `bb_graph_contradictions` | `program_id*`, `offset`, `limit` | List program-scoped relationships whose explicit review history contains opposing verdicts or multiple different corrections. This is historical disagreement, not proof of which side is right; inspect every cited source and preserve the full review history when adding a new decision. Pagination defaults to 100 and caps at 200. |
| `bb_graph_learning_context` | `program_id*`, `limit` | Before a hunt session or related next action, retrieve program-scoped human/agent/tool feedback, accepted or rejected links, skill/knowledge usefulness, and action outcomes. Results are sampled across event types, prioritizing action and review outcomes so frequent recalls cannot crowd them out. Apply relevant lessons and preserve disagreement; inconclusive knowledge-recall records remain in the graph but are omitted here. This is a feedback ledger, not automatic model training. Limit defaults to 30 and caps at 100. |
| `bb_graph_record_learning` | `program_id*`, `event_type*`, `actor*`, `subject_ref`, `subject_label`, `evidence_ref` *+12 more* | Record why a skill/knowledge source was recalled, whether a relation is correct, or how a next action/hypothesis turned out. For event_type=next_action, provide a concrete `action` description, set outcome=recommended, and link its subject when known; the response returns details.action_ref. For action_outcome, set subject_ref to that next_action ref or one from bb_graph_query. For relation_review, subject_ref must be relationship:<id> from bb_graph_query or bb_graph_review_queue. Use this after meaningful human/agent review so later hunt decisions can learn from attributed feedback. Trust boundary: an agent/tool verdict (correct/incorrect) is stored as review_status=agent_reviewed and never raises confidence, proves a chain or hides an edge; only a human review does. outcome=corrected (a durable human edge) is refused for agents/tools: record `incorrect` or `inconclusive` with your evidence and let a human correct it in the portal. Never include credentials, tokens, session material, or raw callback contents. |

## Identity & Test Accounts (12)

| Tool | Parameters (`*` required) | Purpose |
|---|---|---|
| `bb_provision_identity` | `program_id*`, `label`, `email_provider`, `login_url`, `created_by`, `notes` | Self-register: mint a disposable email inbox and open a new account IDENTITY for a program so you DON'T stop and ask the operator for an account. Returns the email address to type into the target's signup form. Then drive signup (browser/curl), call bb_read_inbox to pull the OTP/verification link, confirm it, store the login secret with bb_update_identity, capture the session with bb_save_session (same label), and set status=active. Use distinct labels (attacker/victim/admin/low-priv) for multiple accounts on one program (IDOR/BOLA/priv-esc). Requires the program's self-registration gate to be enabled; keep within the program's scope/ToS. |
| `bb_add_identity` | `program_id*`, `label`, `email_address`, `email_provider`, `email_password`, `login_username` *+6 more* | Record an account you already have (operator-supplied credentials, or one you registered by hand) as an identity — instead of provisioning a fresh disposable inbox. Upserts by (program_id, label). Not gated. Set email_provider='manual' when there is no readable disposable inbox. |
| `bb_list_identities` | `program_id*`, `include_secret` | List self-managed accounts (identities) for a program — labels, emails, and lifecycle status. Secrets omitted unless include_secret=true. |
| `bb_get_identity` | `id*` | Get one identity by ID with its secrets (email password, login secret) so you can log in as it. |
| `bb_update_identity` | `id*`, `login_username`, `login_secret`, `login_url`, `phone`, `status` *+1 more* | Update an identity — store the login secret after registering, advance the lifecycle status (registered→verified→active, or mark expired/burned), set phone or notes. |
| `bb_delete_identity` | `id*` | Delete an identity by ID (e.g. a burned/duplicate account). Does not touch the linked AuthSession — delete that separately if needed. |
| `bb_session_resume` | `program_id*`, `since*` | Get all new/updated work since a timestamp. Use at session start to pick up where you left off. |
| `bb_save_session` | `program_id*`, `label`, `base_url`, `auth_type`, `cookies`, `headers` *+5 more* | Save/refresh a captured authenticated session for a program + identity label. Call after session-capturer extracts cookies from browser_network_requests or a JSON login response. Upserts by (program_id, label). Prefer source='browser_capture' for browser flows, 'api_capture' for JSON API flows. |
| `bb_get_session` | `program_id*`, `label` | Get a ready-to-use captured session (real cookies/headers) for a program + identity label, instead of handling login/MFA/CSRF yourself. This is what any dispatched subagent or curl-based test should call before making authenticated requests. |
| `bb_list_sessions` | `program_id*`, `include_secret` | List captured sessions for a program (labels + metadata only — cookies/headers not exposed unless include_secret=true). |
| `bb_update_session` | `id*`, `status`, `base_url`, `cookies`, `headers`, `browser_profile` *+1 more* | Update a captured session — e.g. mark status=invalid after a 401/redirect-to-login, then dispatch session-capturer to re-login and call bb_save_session under the same label. |
| `bb_delete_session` | `id*` | Delete a captured session. |

## Evaluation & Reporting (10)

| Tool | Parameters (`*` required) | Purpose |
|---|---|---|
| `bb_run_evaluation` | `observation_id`, `hypothesis_id`, `finding_id`, `report_draft_id`, `phase*`, `facts*` *+2 more* | Run the server-authoritative deterministic vulnerability evaluation. Decisions and N/A risk are internal evidence indicators, not platform outcome predictions. |
| `bb_get_evaluation_manifest` | — | Get the authoritative vuln-eval-2 versions, states, decision codes, evidence profiles, and bounded limits. |
| `bb_evaluate_vulnerability` | `finding_id*`, `report_draft_id*`, `profile`, `severity*`, `root_cause*`, `assertions` *+9 more* | Run the shared vuln-eval-2 core and atomically apply its lifecycle decision. |
| `bb_get_executive_report` | `program_id*` | Get a deterministic program-level aggregation of lifecycle, severity, class, assets, and remediation. |
| `bb_get_evaluation` | `id*` | Get one immutable evaluation and its current/stale state. |
| `bb_list_evaluations` | `program_id`, `observation_id`, `hypothesis_id`, `finding_id`, `report_draft_id`, `phase` *+2 more* | List evaluation history or filter the current triage queue. |
| `bb_rate_report` | `finding_id*`, `stars*`, `reason*`, `tags`, `section_ratings`, `author` | Submit a 1-5 star rating with qualitative reasons, feedback tags, and optional section scores for a finding's report. If rated 5 stars, prompts for reference exemplar publication. |
| `bb_get_report_feedback_guidance` | `bug_class`, `platform` | Analyze aggregated rating data across findings to retrieve statistical summaries, most common winning patterns, frequent complaints to avoid, and top exemplar findings. |
| `bb_list_rated_reports` | `ranking`, `bug_class`, `platform`, `limit` | List reports ordered by rating ('top' for 4-5 stars or 'bottom' for 1-2 stars) to inspect user-preferred vs disapproved report patterns. |
| `bb_get_report_exemplar` | `finding_id*` | Inspect the full markdown report content, ratings, and feedback of a specific finding so report-writer can learn exactly how the user prefers reports to be written. |

## Operator Inbox & Notifications (11)

| Tool | Parameters (`*` required) | Purpose |
|---|---|---|
| `bb_notify` | `event`, `payload*` | Send a notification to all configured webhooks (Discord/Telegram). Use to alert the user about important discoveries. |
| `bb_ask_operator` | `subject*`, `message*`, `agent*`, `program_id`, `finding_id`, `kind` *+3 more* | Create a durable bb-huge Inbox message for operator input. This is non-blocking: record the returned inbox ID, stop only the blocked branch, and check it later with bb_get_inbox_message. |
| `bb_list_inbox` | `program_id`, `agent`, `status`, `kind`, `priority`, `limit` | List Inbox messages, classified by program, agent, status, type, and priority. |
| `bb_get_inbox_message` | `id*` | Read one Inbox message and its operator answer. Use the ID returned by bb_ask_operator. |
| `bb_wait_for_operator` | `id*`, `timeout_seconds`, `poll_interval_seconds` | Wait briefly for one saved Inbox request and return immediately when it is answered or dismissed. Use only when no independent work remains and the current turn should stay attached; on timeout, checkpoint awaiting_input and recover later with bb_get_inbox_message. |
| `bb_read_inbox` | `id*`, `match`, `extract` | Read an identity's disposable inbox to pull a verification code or magic link during signup / password-reset — no polling loop, call it when you expect the mail to have arrived. `match` filters messages by subject/sender substring; `extract=true` also returns the OTP codes and links found in each message body. |
| `bb_create_webhook` | `program_id*`, `label`, `purpose`, `finding_id`, `created_by*` | Create a durable, program-scoped webhook.site endpoint before testing blind, delayed, stored/admin-view, or asynchronous behavior such as XSS, SSRF, XXE, cmdi, or SSTI. Returns URL, email, and DNS endpoints; follow with bb_generate_oob_payloads. |
| `bb_list_webhooks` | `program_id*` | List all webhooks for a program. |
| `bb_refresh_webhook` | `program_id*`, `webhook_id*` | Pull new callbacks from webhook.site and store them in the portal. |
| `bb_list_webhook_callbacks` | `program_id*`, `webhook_id*` | List captured callbacks for a webhook. |
| `bb_get_webhook_callback` | `program_id*`, `webhook_id*`, `callback_id*` | Get full metadata, headers, body content, and raw data for one callback. |

## Other Utilities (28)

| Tool | Parameters (`*` required) | Purpose |
|---|---|---|
| `bb_update_status` | `id*`, `status*`, `resolution_code`, `resolution_note`, `report_draft_id` | Quickly update just the status of a finding. When rejecting (denied/duplicate/n/a), record resolution_code so future similar findings are warned. |
| `bb_search_similar` | `target`, `cwe`, `title`, `field` | Search for existing findings similar to what you're about to log. Call this before bb_create_finding_path to avoid duplicates. |
| `bb_bulk_update_status` | `ids*`, `status*` | Update the status of multiple findings at once. |
| `bb_sync_workspace` | `program_id*` | Regenerate the DB-authoritative, agent-readable workspace mirror for a program (observations/, hypotheses/, findings/ as *.generated.md and surface/*.json). Read these files instead of re-fetching; they are overwritten on each sync. Returns a `report_drift` list of hand-written findings/<id>-<slug>.md or reports/<id>-<slug>.md copies whose title no longer matches the portal finding (`stale`) or confirmed/reported/rewarded findings with no hand report yet (`missing`); reconcile each listed path to the portal record. |
| `bb_check_existing_work` | `program_id`, `target`, `title`, `cwe`, `description`, `field` | Check for likely duplicate or related work across findings, observations, and hypotheses before creating a new record. |
| `bb_list_coverage` | `program_id*`, `status` | List endpoint-by-vulnerability-class coverage and the precise program exhaustion summary. |
| `bb_add_coverage` | `endpoint_id*`, `vulnerability_class*`, `identity_label`, `request_variant`, `required`, `status` *+3 more* | Plan one endpoint/vulnerability-class test. Exact repeats for the same identity, request variant, and asset version are rejected. |
| `bb_update_coverage` | `id*`, `required`, `status`, `evidence`, `rationale`, `agent` | Update a planned coverage check with status and durable evidence. |
| `bb_get_config` | — | Get bb-huge runtime configuration (default agent, features, version). Call at session start to discover available features. |
| `bb_list_credentials` | `program_id*` | List stored credentials for a program (labels + metadata only — secrets never exposed). |
| `bb_add_credential` | `program_id*`, `label*`, `credential_type`, `username_encrypted`, `secret_encrypted*`, `url` *+2 more* | Store a credential for a program. Stored as plain text (personal single-operator portal, no vault). Use for login credentials, API keys, and tokens. |
| `bb_delete_credential` | `id*` | Delete a stored credential by ID. |
| `bb_list_alerts` | `program_id*` | List alert rules for a program (including global rules). Shows trigger events and destinations. |
| `bb_add_alert` | `program_id*`, `name*`, `trigger_event*`, `filter_expression`, `webhook_url`, `discord_channel` *+3 more* | Create a new alert rule. Fires when trigger_event matches and optional filter_expression is satisfied. |
| `bb_update_alert` | `id*`, `name`, `trigger_event`, `filter_expression`, `webhook_url`, `discord_channel` *+3 more* | Update an alert rule's fields. |
| `bb_delete_alert` | `id*` | Delete an alert rule by ID. |
| `bb_list_drafts` | `finding_id*` | List report draft versions for a finding, newest first. |
| `bb_create_draft` | `finding_id*`, `title`, `description`, `poc`, `summary`, `impact` *+2 more* | Create a new report draft version for a finding (auto-increments version). Use when iterating on a report before submission. |
| `bb_get_draft` | `finding_id*`, `version*` | Get a specific report draft version by finding_id and version number. |
| `bb_record_test_run` | `finding_id*`, `profile`, `run_kind*`, `outcome*`, `principal_label`, `record*` *+6 more* | Record one immutable field-aware test run. Assertions are not proof; the evaluator derives facts from these records. |
| `bb_transition_vulnerability` | `finding_id*`, `to_state*`, `reason_code*`, `evaluation_id`, `actor` | Request a protected lifecycle transition; invalid edges and unevaluated decision states fail closed. |
| `bb_record_remediation` | `finding_id*`, `summary*`, `owner`, `fix_reference*`, `fixed_version_or_commit*`, `artifact_refs` *+6 more* | Record remediation and enter REMEDIATION through the protected lifecycle. |
| `bb_record_retest` | `finding_id*`, `remediation_id*`, `successful`, `test_run_ids*`, `notes`, `actor` *+5 more* | Record an evidence-linked retest; pass resolves and failure reopens the finding. |
| `bb_record_platform_outcome` | `finding_id*`, `external_report_id`, `platform_url`, `platform_status`, `submitted_at`, `bounty_amount` *+3 more* | Record external platform/report/bounty outcomes separately from technical lifecycle validity. |
| `bb_get_next_work_item` | `kind*`, `program_id` | Get the oldest unclaimed, ready work item for multi-agent orchestration. kind='triage' -> Observation ready to enrich/promote; kind='validate' -> Hypothesis ready for a validator subagent; kind='report' -> confirmed Finding ready for a report-writer subagent. See bb-multiagent-orchestration.md for the full coordinator loop. |
| `bb_release_work_item` | `kind*`, `id*`, `claimed_by*` | Release your claimed work item after failure or timeout. The claimed_by value must match the current owner. |
| `bb_generate_oob_payloads` | `program_id*`, `webhook_token*`, `kind*`, `identifier` | Generate SSRF or XSS callback payloads for a bb-huge webhook. Use a unique opaque identifier per parameter and attempt so later callbacks are attributable. |
| `bb_publish_exemplar_blueprint` | `finding_id*` | Operator action: sanitizes a 5-star report into an anonymized reference exemplar and saves it to .opencode/agent-memory/report-writer/ so it syncs across git repos safely. |
