# Research coverage and composition decisions

As of 2026-10-15. The web-visible Pi catalog advertised **5,566** packages across **112** pages. The catalog landing page and page 2 were inspected along with selected detail pages, search results and primary upstream documentation. This was **not a complete crawl or source audit**. The execution environment could not reach the network, so the bulk downloader did not run successfully. There is no invented complete catalog snapshot in this archive.

The supplied crawler is tested with synthetic pagination fixtures. Run it on a reachable network to collect actual pages, counts, hashes and completeness flags. Even `catalogComplete=true` and `detailsComplete=true` do not mean the executable sources or transitive dependencies were audited. The live page markup can change; a parser failure is explicit, not silently treated as an empty catalog.

## Selected candidates

The table is a design shortlist of 28 candidates, with different review depths stated explicitly. A catalog description or README is not a security endorsement. Optional install profiles include only the four version-pinned candidates checked in detail. No optional package was installed here.

| Package | Review depth | Decision | Reason |
|---|---|---|---|
| pi-cache-optimizer 2.8.25 | catalog detail + README | optional / balanced | Cache diagnostics and prompt stability. Compatibility and savings must be measured locally. |
| @narumitw/pi-usage 0.66.0 | catalog detail + README | optional / balanced | Provider usage and balance visibility; a complement to worker token accounting. |
| pi-web-access 0.41.0 | catalog detail + README | optional / research | Public documentation search/fetch. External providers may receive queries; no private evidence upload by default. |
| pi-subagents 0.78.0 | catalog detail + README / manifest | optional alternative | A richer independent orchestrator; not enabled alongside the built-in pool or claimed to inherit its guards. |
| pi-mcp-adapter | catalog + README / manifest | not default | Current official Pi native MCP provides the required integration surface; avoid duplicate connectors. |
| pi-mcp-extension | catalog metadata | not default | Another MCP bridge; do not stack it with native MCP and a second adapter. |
| pi-memory | catalog metadata | deferred | Separate qmd-style memory would duplicate the local provenance store; semantic retrieval remains a future measured option. |
| gentle-engram | catalog metadata | deferred | Persistent-memory alternative; cross-session/cloud behavior must be evaluated before storing sensitive evidence. |
| pi-active-memory 1.9.0 | search-index metadata | deferred | Vector memory candidate only; not source-audited or installed. |
| @langfuse/pi-observability-plugin | catalog metadata | not default | Tracing can export sensitive prompts and tool outputs; assess self-hosting, retention and redaction separately. |
| @langchain/langsmith-pi-extension | catalog metadata | not default | Independent observability/export boundary; no default evidence egress. |
| @braintrust/pi-extension | catalog metadata | not default | Tracing is useful but should not silently export bounty material. |
| @moyai/pi-session-hoarder | catalog metadata | deferred | Local archival overlaps checkpoints; investigate sensitive transcript retention before adding another archive. |
| @pi-vault/pi-dcp | catalog metadata | deferred | Context pruning can remove evidence needed for verification; test preserved provenance and replay first. |
| pi-background-tasks | catalog metadata | deferred | Potential task-control alternative. No second task daemon or unbounded scheduler in the initial composition. |
| pi-secure-it 2.0.0 | search-index metadata | evaluate separately | OS-sandbox candidate; this package does not implement or claim that sandbox. |
| @gotgenes/pi-permission-system | catalog metadata | evaluate separately | Permission-layer candidate. Check hook order and compatibility instead of assuming controls compose safely. |
| @thurstonsand/pi-permissions | search-index metadata | evaluate separately | Permissions candidate, not source-audited in this review. |
| pi-permission-system 0.8.0 | search-index metadata | evaluate separately | Another permission implementation; avoid duplicate/conflicting approval layers. |
| subagent-isolation 0.9.0 | search-index metadata | evaluate separately | Isolation candidate only. Do not equate its name with proven containment. |
| pi-headless-subagent 1.3.0 | search-index metadata | not default | Overlaps the included bounded reviewer runner. |
| @lpb-work/pi-subagents 1.1.3 | search-index metadata | not default | Alternative delegation stack; compare independently, not additively. |
| @yzlin/pi-subagents 0.7.0 | search-index metadata | not default | Alternative delegation implementation, not reviewed in depth. |
| @everyx/pi-subagent | search-index metadata | not default | Additional orchestration candidate with unverified compatibility. |
| pi-worker-graph | search-index metadata | deferred | Interesting graph/worker direction; no live or source compatibility validation performed. |
| @tallshort/pi-context-prune-manual-plus 1.8.0 | search-index metadata | deferred | Manual context pruning alternative; provenance retention must be demonstrated. |
| @davehardy20/pi-compact-plus | search-index metadata | deferred | Compaction alternative; compare against checkpoint + bounded recall before stacking. |
| @tintinweb/pi-subagents | catalog metadata | not default | Feature-rich alternative scheduler; keep one scheduling authority initially. |

## Requested project inspirations

ARTEX informs the two-layer graph model; RedAmon informs persistence and evidence-linked relationships. These concepts were implemented as small original SQLite/FTS modules rather than installing their autonomous engines or a Neo4j stack. ScopeWeaver is connected through its real Node stdio adapter and existing backend authentication, inspection-only in this package.

The mdpsec public repository supplies a useful stage ordering but not its private operational infrastructure. The bundled skills and prompts are original, use the implemented bb_* tools, and do not call nonexistent YOUR_* helpers. Gate completion means a documented handoff, not a completed exploitation action.

Invisible Playwright was reviewed as a browser alternative but not shipped or enabled: the default uses official Playwright and Chrome DevTools, without stealth/CAPTCHA bypass functionality.

## Primary sources

- https://pi.dev/packages
- https://pi.dev/packages?page=2
- https://pi.dev/packages/pi-cache-optimizer
- https://pi.dev/packages/@narumitw/pi-usage
- https://pi.dev/packages/pi-web-access
- https://pi.dev/packages/pi-subagents
- https://github.com/earendil-works/pi/tree/main/packages/coding-agent/docs
- https://github.com/cskwork/scopeweaver/tree/main/adapters/agent
- https://github.com/bookSiYi1412/ARTEX
- https://github.com/samugit83/redamon
- https://github.com/mdpsec/bug-bounty-hunting-prompts
- https://github.com/feder-cr/invisible_playwright_mcp
- https://github.com/microsoft/playwright-mcp
- https://github.com/ChromeDevTools/chrome-devtools-mcp
- https://docs.caido.io/app/tutorials/mcp
- https://github.com/c0tton-fluff/caido-mcp-server

The exact catalog URLs for every discovery lead are preserved in catalog-selection.json. Search-index-only entries can be stale; recheck them before selecting a version.

## Repository integration limit

Both the public request and the connected GitHub repository lookup failed for ShulkwiSEC/bb-huge-pro, with a 404 response. That can reflect permission, naming or availability; it does not establish that the repository does not exist. No claims about its private architecture, existing hooks, dependencies or license are made. The installer is tested on fixture repositories, not on the unavailable target checkout.
