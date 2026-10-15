# Sources, attribution and dependency boundary

This package's code, roles and skill wording were written for this delivery. It does not vendor the source of the projects below or claim an endorsement. URLs were inspected on 2026-10-15; moving main branches and third-party releases can change. Licenses apply independently and must be checked for the exact versions an operator installs. The MIT file covers this original package, not every connected service or add-on.

| Source | Use in this package |
|---|---|
| https://github.com/earendil-works/pi | Public package, lifecycle, CLI and native MCP API contracts |
| https://github.com/cskwork/scopeweaver | Separate stdio MCP adapter and its authentication/configuration contract |
| https://github.com/bookSiYi1412/ARTEX | Inspiration for separate asset and exploration graphs; no engine copied |
| https://github.com/samugit83/redamon | Inspiration for provenance-aware graph memory; no exploitation engine copied |
| https://github.com/mdpsec/bug-bounty-hunting-prompts | Public stage ordering, adapted into original evidence handoff prompts; no private helper infrastructure assumed |
| https://github.com/microsoft/playwright-mcp | Separate official browser MCP, pinned command configuration |
| https://github.com/ChromeDevTools/chrome-devtools-mcp | Separate official debugging MCP, pinned configuration and telemetry opt-outs |
| https://github.com/c0tton-fluff/caido-mcp-server | Separately installed community Caido MCP referenced by Caido documentation |
| https://github.com/feder-cr/invisible_playwright_mcp | Reviewed as a browser alternative; not distributed or enabled |

ScopeWeaver/ARTEX remain external upstream projects; no claim is made that every potential integration arrangement is automatically compatible with this package's MIT license. Review upstream obligations before distributing modified upstream code or combined deployments.

Optional Pi profiles name independently distributed npm packages: pi-cache-optimizer, @narumitw/pi-usage, pi-web-access and pi-subagents. Their exact selected versions and reviewed catalog URLs are recorded in config/addons.json and research/catalog-selection.json. Installing them is an operator action, not a hidden package lifecycle hook.
