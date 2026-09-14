---
title: HackerOne MCP fails to start across providers
status: shipped
provider: all
reported: 2026-09-14
inbox_id: none
---

# HackerOne MCP fails to start across providers

## Goal
Make the read-only HackerOne MCP start through one verified launcher in Claude,
Codex, and OpenCode.

## Impact
Every provider reports the HackerOne connection as failed, blocking public program,
scope, and disclosed-report intelligence.

## Reproduction and evidence
1. Start the configured `hackertwo/hackerone-graphql-mcp-server:1.0.7` image.
2. Expected: the MCP stdio server initializes.
3. Actual: Docker Hub returns `pull access denied`; the tag endpoint returns HTTP 404.
   The direct provider arguments also pass `${H1_MCP_TOKEN}` literally instead of
   loading the repository `.env`. Setup then aborts on existing vendor directories
   that do not retain `.git`, before it can install a newly added server.

## Proposed change
Launch a vendored, public, read-only stdlib HackerOne MCP through
`scripts/run_platform_mcp.py` in all three provider configs.

## Acceptance checks
- [x] Initialize and list tools through the shared launcher.
- [x] Call one public HackerOne tool successfully.
- [x] Claude, Codex, and OpenCode parity verified.

## Progress
- 2026-09-14: Report created and root cause reproduced. Implementation in progress.
- 2026-09-14: Shipped the shared public launcher. MCP initialize/list/call passed,
  Claude and OpenCode reported connected, Codex registered the same verified command,
  and 23 harness/platform tests passed.
