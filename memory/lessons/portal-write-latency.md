# Portal write latency comes from synchronous workspace exports

Portal mutations formerly ran complete workspace exports both in routes and in
`after_request`, fsyncing unchanged generated files. Keep the DB commit as the
request success boundary; coalesce recoverable mirrors outside HTTP handling,
retain atomic durable writes for changed files, and expose eventual mirror state.

Use a retained idempotency key for observation retries after unknown transport
outcomes; never assume a timeout means a mutation was not committed. Parent/order
indexes and grouped counts keep frontend and MCP reads independent of the number
of programs. Verify SQL counts, filesystem writes and stdio concurrency directly.

See [[2026-10-03-portal-performance]] and `scripts/benchmark_portal.py` for the
synthetic reproduction, measured improvements, regression commands and limits.

## Partial UI updates (2026-10-03)

Whole-document pipeline polling and form redirects consumed resources and lost
operator context. Use allowlisted session fragments and the shared live-fragments
helper for data changes; native navigation remains for changing pages. Preserve
stable record/form keys and drafts, and refresh filter/table caches on bb:updated.
Browser tests found two traps: button.formAction resolves to the document URL even
without an attribute, and cached ETags for an earlier filter yield 304 despite a
different result set currently being rendered. Check hasAttribute('formaction')
and track the rendered URL/fragment before sending If-None-Match. Mutation timeouts
are unknown outcomes, so never automatically retry. Repeatable disposable browser
fixture/check: tests/ui_fragment_fixture.py and tests/ui_fragments.browser.js.
