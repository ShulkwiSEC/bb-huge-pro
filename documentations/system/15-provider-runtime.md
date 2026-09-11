# Multi-provider runtime

The autonomous worker supports Claude Agent SDK, OpenAI Codex SDK, and the
official OpenCode server API. All three share the portal's durable session/event
store, worker process group, MCP server, timeout, request-rate policy, and
normalized console events. Provider-native session IDs are persisted and resumed
only when the selected backend matches the saved backend.

## Configuration

Effective settings use built-in defaults, then repository
`provider-settings.json` (or `BB_HUGE_PROVIDER_CONFIG`), program workspace
`.bb-provider.json`, and finally explicit API/CLI/UI overrides. Supported JSON
keys are `backend`, `model`, and optional positive `budget_usd`. The hunt plan
endpoint returns effective values and their sources. Credentials stay in native
provider stores or environment variables and are never accepted in these files.

## Native behavior

- Claude uses `ClaudeSDKClient`, native hooks, skills, agents, interrupt, and
  resumable sessions. SDK hooks enforce target scope and request policy.
- Codex uses `openai-codex` native threads/turn streams, cached-token telemetry,
  turn interrupt, MCP configuration, and collaborator configs generated under
  `.codex/native-agents/`. Its current auth path does not report dollar cost, so
  cost remains unknown rather than being presented as free.
- OpenCode starts the official binary and uses its HTTP/SSE session contract.
  The blocking message response is completion authority; SSE is observation.
  Session abort handles steering and interruption. Provider-reported usage is
  preserved without locally invented prices.

Run `scripts/sync_codex_harness.py` and `scripts/sync_opencode_harness.py` after
editing canonical `.claude/` rules, agents, or skills. Both support `--check`.
Independent copies are intentional because embedded paths must name the active
provider.

## Lifecycle and safeguards

The portal starts one process group per program. Provider subprocesses remain in
that group, so Stop and the fleet kill switch terminate actual SDK/server work.
Normal OpenCode shutdown requests termination, waits five seconds, then kills it
if required. Hunts also retain bounded turns, wall time, requests/rate,
concurrency, scope, and destructive-action controls. A dollar cap is optional
and operator-selected; there is no arbitrary provider-specific default.

All providers have unrestricted local filesystem and shell execution on the
dedicated project machine: Claude uses `bypassPermissions`, Codex uses its full
access sandbox mode, and OpenCode allows local tools without approval prompts.
This does not bypass program scope, request-rate, credential-leak, destructive
HTTP, or external-submission controls; those protect the authorized engagement,
not the host machine.

`Program.auth_egress` is an operator-approved newline-separated list of exact HTTP(S) origins and
path prefixes used only for login/token traffic. It never becomes attack scope. Loopback is local
infrastructure. Claude enforces scope, auth egress, request limits, and destructive HTTP denial in
native pre-tool hooks. Codex and OpenCode receive the same policy but do not currently expose an
equivalent URL hook in these adapters, so they remain prompt-only for those rows.

Run `.venv/bin/python scripts/provider_parity.py` for the executable offline report and add
`--live` for one real provider smoke turn. Unsupported controls stay explicitly unsupported.
All providers receive the same compact active loop: check prior work, resume/create one coverage
row, run one test, capture evidence, and close or block the row.

Retries are restricted to SDK-classified Codex overload during thread/turn
startup. Authentication, invalid configuration, cancellation, and tool actions
are not blindly retried. Stable provider record keys prevent duplicate usage
accounting.

## Setup and diagnostics

- Claude: install `claude-agent-sdk`; authenticate with Claude Code or an API key.
- Codex: install `openai-codex`; authenticate with `codex login` or
  `OPENAI_API_KEY`.
- OpenCode: install the official `opencode` binary; authenticate with
  `opencode auth login` or a supported provider key.

Use `bb hunt status --program ID`, the web console Session card, and
`GET /api/v1/programs/<id>/hunt/plan` to inspect provider, model, session, usage,
and effective configuration. Raw prompts and credentials are excluded from
telemetry.
