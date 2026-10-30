---
title: Platform MCP launcher rejects installed server directories
status: implementing
provider: all
reported: 2026-10-07
inbox_id: none
---

# Platform MCP launcher rejects installed server directories

## Goal
Start each installed platform MCP from its actual directory.

## Impact
Bugcrowd, YesWeHack, and Intigriti show as failed with zero tools in opencode.

## Reproduction and evidence
1. Run `python3 scripts/run_platform_mcp.py bugcrowd` (likewise `yeswehack` and `intigriti`).
2. Expected: the installed server starts from `mcp_servers/<name>-mcp/`.
3. Actual before the fix: the launcher checks `mcp_servers/<name>/` and exits with "not found".

## Proposed change
Use the `-mcp` suffix for those three directory checks in `scripts/run_platform_mcp.py`.

## Acceptance checks
- [x] Bugcrowd, YesWeHack, and Intigriti complete MCP initialize and tools/list (48, 12, and 6 tools).
- [x] h1-brain initializes and lists 12 tools using the operator's existing `H1_MCP_TOKEN`.
- [x] All providers use the same launcher path.

## Progress
- 2026-10-07: Fixed the directory check and verified MCP protocol startup for all four servers. Mapped the existing `H1_MCP_TOKEN` to the server's expected `H1_API_TOKEN` at launch after an authenticated HackerOne API check returned HTTP 200. Changes remain in the working tree.
