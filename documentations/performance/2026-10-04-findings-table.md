# Findings table redesign — 2026-10-04

The existing dark theme, sidebar, font and purple palette are preserved. Scoped
CSS adds rounded count views, one search line with native popover filters, roomy
rows, dotted severity/status/tag pills and selected-row accent strips. The bulk
menu above the table is replaced by a bottom-centered selection toolbar with
status, agent, severity, CSV export and confirmed deletion. Mobile controls wrap;
the table scrolls horizontally within its frame, not the whole page.

All data changes still use session-authenticated fragments and preserve the
browser document. Count pills update with fragment metadata. A single aggregate
query computes four global counts using only the latest evaluation per finding.
Selected exports filter in SQL before loading records/evaluation fingerprints.
Agent assignment validates the existing AGENTS list; status/severity evaluation
restrictions remain intact.

Two browser pitfalls received regression coverage: controls named `action` mask
HTMLFormElement.action, so the shared helper reads getAttribute('action'); closing
a focused filter must return focus to its summary. Selection persists through
polling, is cleared only after a successful mutation, and survives blocked changes.

Verification:

- 20 focused tests pass (five new design tests, eight fragment tests, seven program
  tests); JS syntax, existing Node performance checks, compilation and diff checks pass.
- Browser check passed selection, assignment, CSV download, delete cancellation,
  evaluation gating, filters/focus, document preservation and mobile containment.
  Downloaded CSV contained only selected IDs 8 and 7 in the synthetic fixture.
- Full suite: 229 tests, six failures and 39 errors. Exact failures match the
  committed baseline list; no new failures. The final SQL-only export optimization
  was rechecked by the focused tests, including its evaluation-row load boundary.
- Independent Impeccable finish review: disposition ship after scoped contrast and
  keyboard-focus corrections. Mechanical detector ran in degraded regex mode
  because parser dependencies were unavailable. Its only warning was the selection
  strip expressly required by the user; it is not a full computed-contrast audit.

Repeat with `.venv/bin/python tests/findings_design_fixture.py`, open its printed
loopback URL and log in with synthetic key `fixture`, then run
`tests/findings_list.browser.js` through CloakBrowser's Playwright code runner.
Only use the disposable fixture. Desktop/mobile captures live locally under
`.impeccable/review/` (ignored); the scoped design contract lives under
`.impeccable/surfaces/`.

Python routes require a portal restart and browsers must reload the CSS/JS.
Production was not restarted. Changes are local on `feat/findings-table-redesign`;
no commit, push or deployment was performed for this redesign.
