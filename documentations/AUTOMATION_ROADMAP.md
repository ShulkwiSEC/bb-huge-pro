# bbhunt automation roadmap

The merge establishes the filesystem and continuity contracts first. The next release
should automate the existing portal workflow without importing a second application
framework or the multi-provider CTF runtime from `oh-my-ctf`.

## 1. Claude Agent SDK worker

- Run one `ClaudeSDKClient` session per active program with the program workspace as
  `cwd`, project settings enabled, the Claude Code system prompt preset, and the
  existing bb-huge MCP server passed explicitly.
- Store the SDK session ID against the program and resume it after process restarts.
- Treat `.bb-hunt-progress` as the portable semantic checkpoint and
  `.bb-hunt-progress.jsonl` as the sanitized evidence ledger; do not depend on the
  machine-local SDK transcript as the only recovery mechanism.
- Use the SDK's native compaction and session support initially. Add custom rollover
  only if measured failures show it is necessary.

## 2. Durable execution

- Add agent-session and normalized runtime-event tables, token/cost totals, and
  start/stop/resume controls to the existing Flask portal.
- Use one dedicated asyncio worker and the existing SQLite work claims/recon jobs.
  Add Redis, Celery, or WebSockets only when one process and HTTP polling stop being
  sufficient.
- Checkpoint progress before compaction, shutdown, retry, or provider errors.

## 3. End-to-end hunt loop

1. Refresh program scope and policy.
2. Run bounded passive then active recon.
3. Capture observations and evidence in the portal.
4. Promote testable hypotheses and dispatch only independent specialist checks.
5. Validate the winning hypothesis and create a finding.
6. Generate a versioned, platform-formatted report draft and duplicate check.
7. Wait for operator approval before report submission or any external follow-up.
8. Monitor status, prepare replies, and preserve reusable knowledge.

All testing may run automatically inside the recorded scope and policy. Hooks must
deny out-of-scope targets, recursive helper delegation, helper lifecycle writes,
credential leakage, and unapproved report/follow-up submission.

## 4. Operations

- Add per-program concurrency, spend, time, and request-rate ceilings.
- Recover stale claimed work and interrupted sessions idempotently.
- Notify on confirmed findings, blocked sessions, approval requests, and platform
  responses.
- Add a shared SDK `SessionStore` only when workers need to resume across machines.
