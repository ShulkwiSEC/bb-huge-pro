# Portal and MCP performance audit — 2026-10-03

The reported OpenCode notice describes writes timing out while reads remain available.
Its cited `memory/inbox/harness-feedback/2026-10-03-portal-write-timeouts.md` is absent
from this checkout. Inspection and failing regression tests establish a matching
request-path problem; this is not a claim that the original live incident was reproduced.

## Confirmed bottlenecks and changes

- Observation/finding mutations exported the complete workspace in the route and
  again in `after_request`. Routes now collect program IDs, including previous
  parents and deleted records, for one refresh per affected program.
- Production mutations now enqueue recoverable DB mirrors. One worker coalesces
  each program's pending work, uses its own app context/session, and serializes
  against explicit exports. Changes arriving during an export trigger another
  pass. API success still means the DB commit succeeded. Changed files retain
  atomic replacement and fsync; unchanged files avoid replacement and fsync.
- SQLite write contention previously waited five seconds then raised an error.
  The default wait is now one second; lock errors roll back and return HTTP 503,
  `error=database_busy`, and `Retry-After: 1`.
- Observation creation accepts a body `idempotency_key` or `Idempotency-Key`
  header. A database unique index on `(program_id, idempotency_key)` protects
  concurrent retries. Reusing the key with the same payload returns the existing
  observation (200, `Idempotency-Replayed: true`); a different payload returns
  409. This is implemented for observations, not every mutation. The MCP tool
  exposes the key; agents must retain it across retries.
- Program/UI/sidebar counts use database aggregates instead of loading each
  program's findings and recon. Dashboard dimensions and trends use aggregates;
  current evaluation selection fetches only the newest evaluation per finding
  instead of rechecking every historical evaluation and loading every finding.
- `/stats` uses one grouped query, preserving field filters and response shape.
- Additive migrations add parent/order indexes and observation retry columns.
- MCP tool calls use four workers and a bounded queue, with serialized stdout.
  Long waits no longer block independent tools. HTTP errors retain JSON/status;
  transport failures mark uncertain write outcomes. No automatic mutation retry.
  Transport telemetry includes method/path/duration, excluding payloads and query strings.
- Frontend search coalesces input events per animation frame, caches table values
  and program section membership, and reorders rows only when sorting changes.

## Reproducible measurements

Run `.venv/bin/python scripts/benchmark_portal.py`. It uses a disposable SQLite
DB and workspace: 16 programs, 320 findings, 320 recon entries, 100 observations.
It does not contact targets or use the operational DB. Compare query/I/O counts;
wall times depend on the machine and filesystem.

| Operation | Before | After |
|---|---:|---:|
| Programs page SELECTs | 47 | 15 |
| Dashboard SELECTs | 63 | 16 |
| MCP stats SELECTs | 78 | 1 |
| Unchanged workspace export fsyncs | 262 | 0 |

One observed before/after run measured programs 90.7/57.8 ms, dashboard 94.8/46.6
ms and stats 37.4/1.5 ms. These are local synthetic measurements, not production
latency guarantees. Unchanged export remains a full comparison pass; eliminating
fsync does not eliminate its linear serialization cost.

## Verification

Focused checks cover contention, retries, concurrent retries, coalescing, latest
mirror contents, unchanged files, fixed query budgets, latest evaluation selection,
legacy schema migration and real stdio concurrency against a local HTTP fixture.
Run:

```sh
.venv/bin/python -m unittest tests.test_workspaces tests.test_programs_page tests.test_mcp_performance tests.test_migrations
node tests/test_frontend_performance.js
.venv/bin/python -m compileall -q app mcp_server.py scripts/benchmark_portal.py
git diff --check
```

The full suite currently has six failures and 39 errors, also observed in an
untouched HEAD archive. Missing context templates in test fixtures account for
most errors; generated harness drift and obsolete skill-text expectations account
for the failures. See `full-suite-existing-failures.txt` for exact test names.
Harness changes are outside this patch; no generated provider files were edited.

## Deployment and practical limits

Restart the portal and MCP bridge to load the changes; migrations run at portal
startup. `WORKSPACE_SYNC_ASYNC=1` is the production default. Tests with standalone
configs default to synchronous mirroring; set `WORKSPACE_SYNC_ASYNC=0` to retain
immediate filesystem mirrors. Responses with scheduled mirrors include
`X-Workspace-Sync: queued`; immediate refreshes use `synchronous`.

The DB is authoritative. Background mirrors may briefly lag; the in-memory queue
is recoverable rather than durable. Startup queues every existing program to
repair mirrors after a crash. Export failures are logged; the next mutation or
explicit `bb_sync_workspace` retries. Explicit sync remains synchronous and can
still time out on exceptionally large workspaces. The export lock is per process;
this implementation matches the existing single-process Waitress deployment.

The original 30-minute live incident and production p95/p99 remain unverified.
Large program-detail pages still render full inventories before client pagination;
changing them to server pagination requires preserving search/sort/tab semantics.
Evidence fingerprinting still reads artifact bytes intentionally to detect tampering.
Third-party platform MCPs were inspected read-only: YesWeHack and Intigriti have
persistent clients; Bugcrowd creates a client per request. Its workload cost was
not measured here and its independently sourced code was not changed. These are
remaining profiling areas, not claims that all performance issues are eliminated.

## Element refresh follow-up

Removed the program-detail pipeline and legacy recon `location.reload()` polls.
Programs and findings lists, inbox replies/dismissals and filters, finding
header/notes/artifacts, and program pipeline/log/identity/observation/hypothesis/
artifact panels now update their section through session-authenticated HTML
fragments. Polls avoid the sidebar and unrelated queries; pipeline polls do not
load identities, inventories or finding evaluations. Hidden tabs/documents pause,
GETs and POSTs have 15-second bounds, polling backs off to 60 seconds, and duplicate
form submissions are suppressed. Timed-out writes are never retried automatically.

The DOM patch preserves matching elements, focus, scroll, open conversations,
selected rows, active tabs and unsaved drafts. Server rendering still controls
escaping. Native form redirects remain available without the enhancement.
Conditional ETags are sent only for the content currently displayed, avoiding
stale results when switching back to a previously visited filter. CSV links track
current filters. Program/finding/inbox counters update with their fragments.

Verification: eight server tests in `tests/test_ui_fragments.py` cover fragments,
permissions, ETags, action responses, fallbacks, all program tab templates and
counter updates. The full suite with the initial six new fragment tests ran 222
tests: the exact same six failures and 39 errors as the previous baseline, no new
failures. The additional two tests passed in the focused run. Browser automation
passed five groups: inbox replies/filtering with a separate unsaved reply,
finding filters including revisiting URLs, finding tags/notes with drafts, program
observations with drafts and active tabs, and program filters after refresh. Each
group asserts the original browser document and sidebar node remain intact.

To repeat the browser check, start `.venv/bin/python tests/ui_fragment_fixture.py`,
open the printed loopback URL, log in with the synthetic key `fixture`, and run
`tests/ui_fragments.browser.js` through the CloakBrowser Playwright code runner's
`filename` parameter. The fixture uses a disposable DB/workspace; do not run the
script against operational data. Also run:

```sh
.venv/bin/python -m unittest tests.test_ui_fragments
node --check app/static/js/live-fragments.js
node tests/test_frontend_performance.js
```

This patch requires a portal restart to load Python routes and a browser refresh
to load the new JavaScript. Production has not been restarted during this work.
Initial full-page loads still render complete inventories; server pagination and
production latency measurements remain the limits described above.
