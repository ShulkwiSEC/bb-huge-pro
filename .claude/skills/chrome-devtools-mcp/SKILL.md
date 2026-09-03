---
name: chrome-devtools-mcp
description: Reference for the chrome-devtools-mcp server (Google's DevTools-Protocol-native browser automation) — exact tool inputs for network request inspection/replay, JS evaluation, console/performance/heap profiling, and the snapshot+uid element model. Use whenever this MCP is enabled and the task needs low-level browser/DevTools instrumentation, not ordinary point-and-click navigation.
---

# chrome-devtools-mcp tools

Present only when enabled in `.claude/mcp-catalog.json` → `.mcp.json`
(`.claude/rules/...` config-sync convention; see `mcp_catalog.py`). This is
the tool reference; there is no separate workflow rule for it yet — decide
when to reach for it per-challenge using the guidance below.

## vs. claude-in-chrome — which one to use

Both control a real Chrome browser. `claude-in-chrome` is this harness's
existing, already-wired browser tool for ordinary navigate/click/type/
screenshot/read_page work — keep using it for that. Reach for
`chrome-devtools-mcp` specifically when a task needs what claude-in-chrome
doesn't expose:

- Raw network requests/responses (headers, bodies, timing) — `list_network_requests`/`get_network_request`.
- Arbitrary JS evaluation with a real return value — `evaluate_script`.
- Console messages with stack traces, filterable by type — `list_console_messages`.
- Performance traces / Core Web Vitals / Lighthouse audits.
- JS heap snapshots (memory-leak/retained-object style puzzles).
- Chrome extension install/inspect/trigger.
- Network/CPU/geolocation/color-scheme emulation.

Don't run both against the same page in the same task — pick one per page
to avoid two tools fighting over the same browser/tab state.

## Security note (from upstream README)

This server exposes full page content — including anything currently
rendered or requested — to the MCP client. Treat captured network bodies,
headers, cookies, and console output the same as any other webhook/callback
evidence: redact tokens, credentials, and secrets in reports and memory per
`.claude/rules/webhook.md`'s spirit. Only real Google Chrome / Chrome for
Testing is officially supported; other Chromium builds may behave
unexpectedly. Performance tools may send trace URLs to Google's CrUX API
unless the server was started with `--no-performance-crux` — don't rely on
performance tooling against a target whose URL itself must stay private
unless that flag is set.

Unlike claude-in-chrome (where triggering a JS `alert`/`confirm`/`prompt`
blocks the extension and requires manual dismissal), this server has a
dedicated `handle_dialog` tool and an `evaluate_script` `dialogAction`
parameter — dialogs are safe and expected to interact with here, not
something to avoid triggering.

## The uid + pageId model

Almost every tool takes `pageId` (from `list_pages`/`new_page`/
`select_page`) to target a specific browser tab. Interaction tools
(`click`, `fill`, `hover`, `drag`, `upload_file`) take a `uid`, not a CSS
selector — get one by calling `take_snapshot(pageId)` first, which returns
a text accessibility-tree snapshot listing every element with its `uid`.
Always snapshot before interacting; don't guess a uid or reuse one from a
stale snapshot after the DOM changed.

## Key tools (full parameters)

**take_snapshot** — `pageId` (required), `filePath` (optional, save instead
of inline), `verbose` (optional, full a11y tree). Returns the uid-labeled
element list every interaction tool depends on.

**click** — `pageId`, `uid` (required); `dblClick`, `includeSnapshot`
(optional).

**evaluate_script** — `function` (required, JS function declaration),
`pageId` (required); `args`, `dialogAction` (`"accept"`/`"dismiss"`/prompt
string, defaults to accept), `filePath`, `waitForStableDom` (default true,
optional).

**list_network_requests** — `pageId` (required); `resourceTypes` filter,
`includePreservedRequests` (last 3 navigations), `pageIdx`/`pageSize` for
pagination.

**get_network_request** — `pageId` (required); `reqid` (omit for the
DevTools-selected request), `requestFilePath`/`responseFilePath` to save
bodies to disk instead of returning inline — use this for large response
bodies.

**list_console_messages** — `pageId` (required); `types` filter (log/
warning/error/...), `includeStackTraces`, `includePreservedMessages`,
`pageIdx`/`pageSize`.

**emulate** — `pageId` (required); `networkConditions` (Offline/Slow 3G/
Fast 3G/Slow 4G/Fast 4G), `cpuThrottlingRate`, `colorScheme`, `geolocation`
(`"lat,long"`), `userAgent`, `viewport`
(`"widthxheightxratio[,mobile][,touch][,landscape]"`), `extraHttpHeaders`
(JSON string).

**wait_for** — `pageId`, `text` (required, non-empty array — resolves when
any value appears); `timeout` (ms, 0 = default).

## Everything else, by category (one-liner)

**Input:** `fill` (types/selects into a uid), `fill_form` (multiple
elements at once), `hover`, `drag` (uid onto uid), `press_key` (e.g.
`"Control+A"`), `type_text` (types into currently focused input, optional
submit key), `upload_file`, `handle_dialog` (accept/dismiss with optional
text), `click_at` (x,y coordinates — requires `experimentalVision`).

**Navigation:** `list_pages`, `new_page`, `select_page`, `close_page`,
`navigate_page` (URL/back/forward/reload, optional cache control).

**Emulation:** `resize_page` (width/height).

**Performance:** `performance_start_trace`, `performance_stop_trace`,
`performance_analyze_insight` (Core Web Vitals / load analysis detail).

**Debugging:** `get_console_message` (one message by ID), `take_screenshot`
(png/jpeg/webp, page or element), `lighthouse_audit` (accessibility/SEO/
best-practices), `screencast_start`/`screencast_stop` (requires
`experimentalScreencast`).

**Memory (heap snapshots):** `take_heapsnapshot`, `close_heapsnapshot`,
`compare_heapsnapshots`, `get_heapsnapshot_summary`,
`get_heapsnapshot_details`, `get_heapsnapshot_class_nodes`,
`get_heapsnapshot_object_details`, `get_heapsnapshot_edges`,
`get_heapsnapshot_retainers`, `get_heapsnapshot_retaining_paths`,
`get_heapsnapshot_dominators`, `get_heapsnapshot_duplicate_strings`,
`query_heapsnapshot_objects` (filter by class/property/type/size).

**Extensions:** `list_extensions`, `install_extension` (unpacked, by
folder path), `reload_extension`, `trigger_extension_action`,
`uninstall_extension`.

**Third-party / WebMCP:** `list_3p_developer_tools`,
`execute_3p_developer_tool`, `list_webmcp_tools`, `execute_webmcp_tool` —
tools a page itself exposes; only relevant if a challenge's page ships its
own developer/WebMCP tooling.

**PWA:** `install_pwa`, `launch_pwa`, `uninstall_pwa`, `get_os_app_state` —
rarely relevant to CTF work, present for completeness.

## When this is the right call for a CTF challenge

- **black-box-web** (esp. `black-box-web-recon`/`black-box-web-protocol`):
  `list_network_requests`/`get_network_request` to see real API/GraphQL
  traffic and headers a page's JS makes but never shows in visible HTML.
- **client-side puzzles** (`black-box-web-client`, misc): `evaluate_script`
  to run/inspect obfuscated JS in the actual page context instead of
  reimplementing it statically; `list_console_messages` for logged clues.
- **Heap/memory-shaped puzzles:** the heap-snapshot tool family, when a
  challenge hides state in retained JS objects rather than the DOM/network.
- Prefer claude-in-chrome for everything else — don't reach for this MCP's
  larger tool surface out of habit.
