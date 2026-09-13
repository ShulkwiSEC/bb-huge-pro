# Goal: live bb-huge webhook MCP acceptance test

Act as an independent acceptance tester. Do not edit repository files, run migrations, restart services, or contact any bug-bounty target.

Use only the `bb-huge` MCP tools plus a benign local shell HTTP client when needed. Program ID 5 is authorized for this test. Use correlation ID `mcp-live-20260912-200000` and label every created record `[MCP LIVE TEST] mcp-live-20260912-200000`.

Exercise every webhook MCP tool exposed by the server:

1. Create one general-purpose webhook as `codex` and retain its returned portal webhook ID, token, HTTP URL, email address, and DNS name.
2. List program 5 webhooks and prove the created ID appears exactly once.
3. Generate both SSRF and XSS payload sets using identifier `mcp-live-20260912-200000`; verify the returned payloads reference the created token and identifier.
4. Send one benign HTTP POST directly to the created HTTP URL with header `X-BB-Huge-Test: mcp-live-20260912-200000` and JSON body `{"test":"mcp-live-20260912-200000","safe":true}`. This is the only authorized external request.
5. Refresh the webhook until the callback is imported, stopping after three attempts.
6. List callbacks and locate the matching correlation ID.
7. Get that callback by ID and verify the full headers, body, and raw data preserve the correlation value.

Return a compact table with each MCP tool marked PASS, FAIL, or NOT RUN, exact portal IDs, evidence from returned fields, and any readiness blocker. Do not claim success from HTTP status alone. Do not create findings, observations, hypotheses, artifacts, accounts, or reports. Do not delete the retained test webhook/callback because the operator wants to inspect them in the portal.
