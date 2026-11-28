---
name: bb-huge/mcp-tools
description: >
  Load this sub-skill when you need the full MCP tools reference for the bb-huge
  portal. Contains every tool grouped by category with behavioral notes, identity
  management rules, and webhook/OOB integration patterns. The router has a
  condensed summary; load this for complete tool selection guidance.
---

# MCP Tools Reference

All portal operations use the `bb-huge` MCP server. Auth is via `X-Dev-Key`
header automatically — no extra setup needed.

## Findings

| Tool | When to use |
|------|-------------|
| `bb_create_finding_path` | Create a finding whose `report_path` points at an already-written workspace `.md` report; manual/import compatibility path otherwise, programmatic work must promote an approved hypothesis |
| `bb_list_findings` | Search or review findings — filter by `field` |
| `bb_get_finding` | Full details of one finding, including `report_path` and its live `report_content` |
| `bb_update_finding_path` | Add/replace `report_path`, CWE, or any other field |
| `bb_update_status` | Advance status through workflow |
| `bb_delete_finding` | Remove a finding (use sparingly) |
| `bb_bulk_update_status` | Update status of multiple findings at once |
| `bb_search_similar` | Check for duplicates before creating |

`lifecycle_state` is authoritative and advances only through the protected v2 engine.
Legacy `status` remains a compatibility view; platform and financial outcomes are
stored separately and never erase technical validity.

When supplied, `victory_message` is a first-person,
technically specific account of how you proved the issue and its impact. Name
the decisive exploit path and tools or techniques, keep it under 700 characters,
and write it yourself rather than using a generic template. Discord uses this
line as the finding announcement; its surrounding tone adapts to severity.

## Programs, Recon & Context

| Tool | When to use |
|------|-------------|
| `bb_list_programs` | Look up programs to find their IDs |
| `bb_create_program` | Create new program entry with scope |
| `bb_update_program` | Update program fields |
| `bb_delete_program` | Delete program and all its records |
| `bb_get_program_brief` | **START HERE** — compact briefing before work starts |
| `bb_add_recon` | Log recon data (subdomains, endpoints, tech) |
| `bb_delete_recon` | Delete a recon entry |
| `bb_get_context` | Retrieve pre-hunt Q&A data for a program |
| `bb_save_context` | Save pre-hunt Q&A answers |

## Observations, Hypotheses & Evidence

| Tool | When to use |
|------|-------------|
| `bb_log_observation` | Weak signal, incomplete recon observation |
| `bb_update_observation` | Update observation fields |
| `bb_delete_observation` | Delete an observation |
| `bb_log_hypothesis` | Stronger candidate before promotion |
| `bb_update_hypothesis` | Update hypothesis fields, including `report_path` once the report is written |
| `bb_delete_hypothesis` | Delete a hypothesis |
| `bb_attach_http_pair` | Structured HTTP request/response as evidence |
| `bb_promote_observation` | Convert observation → linked hypothesis |
| `bb_create_finding_path(hypothesis_id=...)` | Promote hypothesis → linked finding; no separate promote tool — it inherits the hypothesis's `report_path` |
| `bb_run_evaluation` | Run deterministic intake, validation, or submission evaluation |
| `bb_get_evaluation_manifest` | Resolve authoritative versions, states, profiles, reason codes, and limits |
| `bb_record_test_run` | Persist one immutable field-aware execution record |
| `bb_evaluate_vulnerability` | Run the shared v2 core and atomically apply its decision |
| `bb_transition_vulnerability` | Request a protected non-evaluation lifecycle edge |
| `bb_record_remediation` / `bb_record_retest` | Track fix verification; pass resolves, failure reopens |
| `bb_get_executive_report` | Aggregate lifecycle, severity, class, assets, and remediation |
| `bb_record_platform_outcome` | Store external report/bounty outcomes without overwriting technical validity |
| `bb_get_evaluation` / `bb_list_evaluations` | Read immutable results and stale state |
| `bb_check_existing_work` | **BEFORE creating any record** — check duplicates |
| `bb_upload_attachment` | Screenshots, Burp exports, scripts |

## Hunt Graph & Attack Chains

A typed knowledge graph, not a wiki of "these are related" links. Nodes: hosts, endpoints,
data fields (`uuid`, `username`...), identities, techniques, outcomes, hypotheses, findings,
webhooks, evidence. Edges are registered predicates (`LEAKS_FIELD_FROM_INPUT`,
`REQUIRES_PARAM`, `SATISFIES_REQUIRED_PARAM`, `ENABLES_CROSS_HOST_CHAIN`,
`COMPLETES_ATTACK_CHAIN`, `BACKS`, `SHARES_MECHANISM_WITH`...) with props, a numeric
confidence, and a derivation: `observed` (read directly from a source), `inferred` (a guess,
capped ≤0.70, drawn dashed amber in the UI), `structural` (navigation only, never evidence),
or `human` (a durable person-made assertion). Full parameter reference and worked examples:
`.opencode/skills/bb-huge-mcp/references/graph-and-chains.md`.

| Tool | When to use |
|------|-------------|
| `bb_graph_query(mode="chains")` | **Start here for attack paths** — cross-endpoint/cross-host data-flow chains ending in an outcome, best first; inferred hops are guesses, replay the cited HTTP pair before reporting |
| `bb_graph_query(mode="ontology")` | List every registered predicate with its domain, range and required props |
| `bb_graph_query` (default `mode="neighbors"`) | Walk the graph one hop at a time from a `ref`; `direction="lineage"` traces a node's path back to the program root |
| `bb_graph_source_records` | Read the raw recon row/line behind a node or edge, instead of re-opening the file |
| `bb_graph_review_queue` | Inferred edges still needing review, including quarantined predicate-registry violations |
| `bb_graph_unlinked_nodes` | Recon signals with no evidence relationship yet — a direct source of untested leads |
| `bb_graph_contradictions` | Nodes whose review history has opposing verdicts — resolve or flag before relying on them |
| `bb_graph_learning_context` | Before a hunt branch — prior human/agent feedback, accepted/rejected links, skill usefulness |
| `bb_graph_record_learning` | Write back a relation review, action outcome, or skill/knowledge recall so the next session doesn't re-derive it |

A `relation_review` or `action_outcome` from an agent/tool is stored as `agent_reviewed` and
never raises confidence or proves a chain — only a human review (`outcome="corrected"`, refused
for agents) does. Never treat a `structural` or `inferred` edge as proof.

## Memory-first lookup

At program load and after meaningful new target evidence, read accumulated hunting knowledge
technology-first instead of matching a static registry:

1. `memory/programs/<slug>/` — what was already tried on this exact target.
2. `memory/technologies/<tech>/` — `dead-ends.md`, `effective-techniques.md`, `fingerprints.md`,
   `defensive-behaviors.md`, `false-positives.md` for this stack.
3. Accumulated heuristics.
4. `memory/kb/<source>/` — ingested external reference corpora, keyed by vuln class
   (`memory/kb/manifest.json` lists what's available; add one with
   `python3 scripts/ingest_corpus.py <git-url>`).

Skip recorded dead ends rather than retesting them, and at session end write back what this session
learned. These are leads, not proof or authorization — still verify every candidate on the in-scope asset.

## Assets & Endpoints

| Tool | When to use |
|------|-------------|
| `bb_list_assets` | View all assets under a program |
| `bb_add_asset` | Log discovered domain, subdomain, API host |
| `bb_update_asset` | Change kind, environment, or deactivate |
| `bb_delete_asset` | Remove an asset and its endpoints |
| `bb_batch_add_assets` | **Batch-create multiple assets at once** — use during init instead of calling bb_add_asset repeatedly |
| `bb_get_scope_history` | Show all assets with version numbers and deprecation info |
| `bb_bump_asset_version` | Bump version counter after scope changes; optionally deprecate assets |
| `bb_list_endpoints` | Browse API routes under an asset (supports `q`/`limit`/`offset`) |
| `bb_add_endpoint` | Document a single URL path with method, auth info |
| `bb_update_endpoint` | Fix path or metadata |
| `bb_delete_endpoint` | Remove stale endpoint |
| `bb_batch_add_recon` | **Bulk-import recon entries from real tool output** — use instead of many `bb_add_recon` calls |
| `bb_batch_add_endpoints` | **Bulk-import endpoints from a URL list** — auto-creates the parent Asset by hostname |
| `bb_search_endpoints` | Cross-asset path search, bounded by `limit`/`offset` — use instead of dumping the whole endpoint table |
| `bb_get_recon_summary` | Counts only (recon/assets/endpoints) — check this before running your own recon or listing everything |

## Work Queue (Multi-Agent Orchestration)

| Tool | When to use |
|------|-------------|
| `bb_get_next_work_item` | Find the oldest unclaimed observation/hypothesis/finding ready for triage/validate/report |
| `bb_claim_work_item` | Claim it before dispatching a subagent, so parallel dispatches don't collide |
| `bb_release_work_item` | Release a claim if the dispatched subagent failed or timed out |

Splitting a hunt across specialist subagents (recon/validate/report in
parallel instead of one linear session)? See
`references/bb-multiagent-orchestration.md` for the full coordinator loop.

**Vuln-class hunting specialists (tool-first).** Beyond the lifecycle agents
(recon/identity/validator/chain-builder/report-writer), the roster now has
per-class web hunters, all registered in `coordinators.json`:
`access-control-hunter`, `auth-hunter`, `ssrf-hunter`, `xss-hunter`,
`injection-hunter`, `csrf-cors-clickjacking-hunter`, `file-upload-traversal-hunter`,
`smuggling-cache-hunter`, `oauth-sso-hunter`, `api-security-hunter`, `graphql-hunter`,
`business-logic-hunter`, `race-condition-hunter`, `js-recon-hunter`, `exposure-hunter`.
When these specialists are installed, dispatch them to use the installed arsenal (`references/tool-arsenal.md` — ffuf/nuclei/sqlmap/dalfox/wpscan/
jwt_tool/subfinder/…), then manually verify and prove impact. Downloaded real-world
reference agents (MIT) live in `references/community-agents/`.

Run a repeatable multi-agent flow with a **playbook** in `references/playbooks/`:
`new-target-triage`, `full-web-assessment`, `authz-sweep`, `api-assessment`,
`confirm-and-report`.

## Browser Sessions (Authenticated Testing)

| Tool | When to use |
|------|-------------|
| `bb_save_session` | Save/refresh a captured session (usually called by `bb-import-har.py`, not directly) |
| `bb_get_session` | **Get real cookies/headers for a program+label before any authenticated request** — never handle login yourself |
| `bb_list_sessions` | See which identities (labels) have been captured for a program |
| `bb_update_session` | Mark a session `status="invalid"` after a 401/redirect-to-login |
| `bb_delete_session` | Remove a captured session |

Only testing the unauthenticated surface, or curl-guessing endpoints from
obfuscated JS? Stop — see `references/bb-browser-and-sessions.md` for real
browser navigation (browsermcp) and how one HAR import gives every agent a
reusable authenticated session.

## Configuration & Initialization

| Tool | When to use |
|------|-------------|
| `bb_get_config` | Discover runtime settings (default agent, feature flags, version) — call at session start |

## Credentials Vault

| Tool | When to use |
|------|-------------|
| `bb_list_credentials` | List stored credentials (labels/metadata only, no secrets) |
| `bb_add_credential` | Store a program credential using the portal's configured credential storage |
| `bb_delete_credential` | Remove a stored credential |

**Storage**: Do not assume encryption from the tool name or UI. Treat stored credentials as sensitive and follow the portal runtime's actual storage/security configuration. Keep raw secrets out of notes, handoffs, logs, and prompts unless a credential tool explicitly requires the value.

## Identities — Self-Managed Target Accounts

If a target needs authentication and no controlled account is stored, follow `references/identity-management.md`. Self-registration is allowed only when the program explicitly permits it; otherwise ask the operator once and continue independent in-scope work.

| Tool | When to use |
|------|-------------|
| `bb_provision_identity` | Mint a disposable email + open a new account identity. Requires the program's self-registration gate. |
| `bb_read_inbox` | Read the disposable inbox to pull an OTP / magic link during signup or password reset (`extract=true` returns codes+links). No polling loop. |
| `bb_add_identity` | Record an account you already have (operator-supplied or hand-registered); `email_provider="manual"`. |
| `bb_list_identities` / `bb_get_identity` | See a program's accounts + lifecycle status; get one with its secrets to log in. |
| `bb_update_identity` | Store the login secret after registering; advance status `registered→verified→active`, or mark `expired`/`burned`. |
| `bb_delete_identity` | Remove a burned/duplicate account. |

- **Gate**: `bb_provision_identity` requires `self_registration_allowed=true`.
  If it is off, ask once via `bb_ask_operator`, record the Inbox ID, and continue
  independent work. Save successful sessions with `bb_save_session`.
- **Many accounts per program**: use distinct labels (`attacker`, `victim`,
  `admin`, `low-priv`). One account can't prove IDOR/BOLA/priv-esc — provision
  the second before you need it.
- **After login succeeds**, capture the cookie session with `bb_save_session`
  under the **same label**, then set the identity `status=active`. Every other
  fork reuses it via `bb_get_session` — never re-log-in per fork.
- **Human-only steps** (SMS/phone verification, CAPTCHA, phone-gated 2FA): the
  agent can't do these — escalate via `bb_ask_operator`, store the phone on the
  identity, and continue. Secrets are returned only with `include_secret`.

## Alert Rules

| Tool | When to use |
|------|-------------|
| `bb_list_alerts` | View alert rules for a program |
| `bb_add_alert` | Create rule that fires on events (finding.created, finding.confirmed, etc.) |
| `bb_update_alert` | Change trigger, destination, or active state |
| `bb_delete_alert` | Remove an alert rule |

Events: `finding.created` / `finding.confirmed` / `finding.reported` / `finding.rewarded` / `finding.denied` / `recon.added`. Optional `filter_expression` constrains payloads by JSON substring match.

## Report Drafts

| Tool | When to use |
|------|-------------|
| `bb_list_drafts` | List all draft versions for a finding |
| `bb_create_draft` | Save a new draft version (auto-increments version) |
| `bb_get_draft` | Retrieve a specific version |

Use to iterate on a report before submission. Each `bb_create_draft` call creates a versioned snapshot. The latest version is always the highest version number.

## Session Resume

| Tool | When to use |
|------|-------------|
| `bb_session_resume` | Get all new/updated work since a timestamp — use at session start |

```json
bb_session_resume({ "program_id": 1, "since": "2026-06-18T00:00:00" })
```

Returns a diff bundle: new findings, updated findings, new observations, new hypotheses, new recon entries.

## Notifications & Stats

| Tool | When to use |
|------|-------------|
| `bb_get_stats` | Dashboard summary — totals by severity/status/agent/field |
| `bb_notify` | Send alert to Discord/Telegram webhooks |
| `bb_add_note` | Log progress or dead ends without overwriting fields |
| `bb_delete_note` | Delete a note from a finding |

## Out-of-band Webhooks

| Tool | When to use |
|------|-------------|
| `bb_create_webhook` | Create a program-scoped webhook.site endpoint for one bounded OOB hypothesis |
| `bb_list_webhooks` | Find existing webhook endpoints for a program |
| `bb_generate_oob_payloads` | Generate SSRF or XSS payloads with a unique correlation identifier |
| `bb_refresh_webhook` | Pull new webhook.site callbacks into durable portal storage |
| `bb_list_webhook_callbacks` | Review captured callback summaries |
| `bb_get_webhook_callback` | Inspect full headers, query, body, and raw callback evidence |

Load the `webhook-oob` skill before using these tools. It owns endpoint
isolation, callback attribution, evidence preservation, and impact boundaries.

## Operator Inbox

| Tool | When to use |
|------|-------------|
| `bb_ask_operator` | Persist an operator-only question, blocker, review, or notice; returns immediately with an Inbox ID |
| `bb_list_inbox` | Filter messages by program, agent, status, type, or priority at session start/resume |
| `bb_get_inbox_message` | Retrieve the authoritative operator answer for a saved Inbox ID |
| `bb_wait_for_operator` | Keep the current turn attached for a bounded wait and return as soon as the saved request is answered or dismissed |

Follow `references/inbox.md`. Record returned IDs in `PROGRESS.md`, stop
only the dependent branch, and never treat Discord as a reply channel. Waiting
does not resurrect a completed provider session; later sessions recover the
same answer with `bb_get_inbox_message`.

**Agent identity rule**: Always set `agent` to your identity (dont use other agents identity or name)
(`gemini-cli`, `opencode`, `opencode`, `opencode`, `opencode`).
as ai agent , Never use `manual` unless a human is entering through the web UI.

Full tool reference: `<skill-base-path>/references/tools-list.md`
