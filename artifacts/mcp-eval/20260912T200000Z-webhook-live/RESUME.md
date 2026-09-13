# Resume live webhook MCP acceptance test

Continue using program `5`, webhook ID `2`, token `419c43a4-bb78-4fb4-8528-2edc341175f4`, and correlation ID `mcp-live-20260912-200000`.

Do not create another webhook or send another external callback. Exercise `bb_refresh_webhook` up to three times, then `bb_list_webhook_callbacks`, then `bb_get_webhook_callback` for the matching request. Verify that its headers, full body, and raw data preserve the correlation value. Re-run `bb_list_webhooks` to confirm the retained webhook still appears exactly once.

Return a compact PASS/FAIL table and final readiness verdict. Do not edit files, create other portal records, or delete anything.
