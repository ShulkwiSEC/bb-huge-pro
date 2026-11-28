---
name: bb-huge-mcp
description: Use when an agent has direct MCP tool access to the bb-huge portal server (tools named `bb_*`, exposed as `mcp__bb-huge__bb_*`) and needs the exact tool name, parameter schema, or a worked example call — findings, recon, assets, endpoints, observations, hypotheses, the hunt graph and attack chains, evaluation/lifecycle, work queue, sessions, identities, credentials, alerts, webhooks/OOB, operator inbox, report drafts, or pipeline sync. Not for hunting strategy (see bb-huge) or shell/CLI access (see bb-cli, for agents without native MCP tool calls).
---

# bb-huge-mcp

Tool-by-tool reference for the bb-huge MCP server: every `bb_*` tool's parameters and a
runnable example. `bb-huge` owns *when* and *why* to act; this skill owns the exact call.

## When to use this vs. bb-cli

Two interfaces reach the same Portal:

- **This skill (MCP tools)** — the agent calls `mcp__bb-huge__bb_*` directly. Use when the
  harness exposes these as native tools (Claude Code, any MCP-aware client).
- **`bb-cli`** — the agent shells out to the `bb` CLI (`bb capabilities --json`, etc.). Use
  when the harness has no MCP tool access and only a shell (OpenCode specialists today).

Same server, same records — pick whichever interface your harness actually exposes. Don't
reimplement one through the other.

## Auth and transport

No setup call is needed. The `X-Dev-Key` header is attached automatically by the harness's
MCP client config; every tool call below is ready to use as-is.

## Cross-cutting rules (read once, applies everywhere)

- **`lifecycle_state` is authoritative; `status` is a compatibility view.** Only
  `bb_evaluate_vulnerability` and `bb_transition_vulnerability` move `lifecycle_state`, and
  both fail closed on an invalid edge. `bb_update_status` / `bb_update_finding_path` can set
  the legacy `status` field but never substitute for an evaluation gate before `confirmed`.
- **Report bodies live on disk, not in the database.** `bb_create_finding_path` and
  `bb_update_hypothesis`/`bb_update_finding_path` take a `report_path` — a path to a `.md`
  file you write yourself into the program workspace *first* — not inline `description`/`poc`
  strings. The file is the single source of truth; the Portal row only points at it.
- **Check before you create.** Call `bb_check_existing_work` (or `bb_search_similar` for
  findings specifically) before `bb_log_observation` / `bb_log_hypothesis` /
  `bb_create_finding_path` to avoid duplicate records.
- **Claim before you dispatch.** Multi-agent work goes through `bb_get_next_work_item` →
  `bb_claim_work_item` → do the work → `bb_release_work_item` on failure/timeout. Never start
  parallel work on an unclaimed item.
- **Pagination.** List tools that can return a lot (`bb_list_findings`, `bb_search_endpoints`)
  take `limit`/`offset` (sane defaults, hard caps noted per-tool) — page through large result
  sets instead of asking for everything at once.
- **Idempotency.** Where a tool exposes `idempotency_key` (e.g. `bb_log_observation`), reuse
  the same key with the same payload when retrying after an uncertain write outcome, instead
  of guessing whether the first call landed.
- **Secrets stay out of free text.** Identity/credential secrets are returned only with
  `include_secret=true` on the matching list/get call — never echo them into notes, handoffs,
  or `bb_ask_operator` messages.
- **Agent identity.** Pass your own real identity as `agent`/`actor`/`created_by`/`captured_by`
  (`claude-code`, `opencode`, `codex`, `gemini-cli`, …) — never another agent's name, and never
  `manual` unless a human is acting through the web UI.

## Tool categories

| Category | Reference | Tool count |
|---|---|---|
| Findings & collaboration | `references/findings.md` | 13 |
| Programs & scope | `references/programs-and-scope.md` | 9 |
| Recon, assets & endpoints | `references/recon-assets-endpoints.md` | 20 |
| Observations, hypotheses & evidence | `references/observations-hypotheses-evidence.md` | 10 |
| Hunt graph & attack chains | `references/graph-and-chains.md` | 7 |
| Vulnerability evaluation & lifecycle | `references/vulnerability-evaluation-lifecycle.md` | 11 |
| Work queue & browser sessions | `references/work-queue-and-sessions.md` | 8 |
| Identities & credentials | `references/identities-and-credentials.md` | 10 |
| Alerts, webhooks & OOB | `references/alerts-webhooks-oob.md` | 10 |
| Operator inbox & report drafts | `references/inbox-and-reports.md` | 12 |
| Pipeline & workspace sync | `references/pipeline-and-workspace-sync.md` | 7 |

117 tools total. Load only the reference file(s) for the category your next call needs —
do not bulk-load all eleven.

## Minimal end-to-end example

Orient → log a signal → promote it → evaluate → close the loop:

```json
// 1. Orient
{"tool": "bb_get_program_brief", "args": {"program_id": 1}}

// 2. Log a weak signal
{"tool": "bb_log_observation", "args": {
  "program_id": 1, "title": "Admin API returns 200 with no session cookie",
  "category": "access_control", "confidence": "medium", "priority": "hot",
  "rationale": "No auth check observed on /api/admin/users; needs a control request"
}}

// 3. Promote to hypothesis once it looks real
{"tool": "bb_promote_observation", "args": {
  "id": 42, "title": "Missing authz on /api/admin/users allows unauthenticated read",
  "weakness_hint": "CWE-862", "severity_hint": "high", "confidence": "high",
  "attack_path": "Unauthenticated GET /api/admin/users returns full user list"
}}

// 4. Write the report body to disk, then point the hypothesis at it
// (write programs/<slug>/findings/42-missing-authz-admin-users.md yourself first)
{"tool": "bb_update_hypothesis", "args": {
  "id": 7, "status": "confirmed",
  "report_path": "findings/42-missing-authz-admin-users.md"
}}

// 5. Promote the confirmed hypothesis into a finding — inherits report_path
{"tool": "bb_create_finding_path", "args": {
  "title": "Missing authz on /api/admin/users", "target": "api.example.com",
  "severity": "high", "hypothesis_id": 7
}}
```

See `references/vulnerability-evaluation-lifecycle.md` for the mandatory evaluation gate
between "confirmed hypothesis" and a platform-ready finding.
