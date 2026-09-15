---
title: bb_save_context stores context under data.data
status: shipped
provider: all
reported: 2026-09-15
inbox_id: 463a02b4b93d43c3be129efb0a0ad569
---

# bb_save_context stores context under data.data

## Goal
Make `bb_save_context({program_id, data})` persist the caller's object as the target context without adding an extra `data` layer.

## Impact
Program initialization silently stores malformed context, so consumers expecting `target_context.data.<key>` instead receive `target_context.data.data.<key>` and may miss authorization, scope, or access requirements.

## Reproduction and evidence
1. Call `bb_save_context({program_id: 21, data: {engagement_type: "private"}})`.
2. Expected: `bb_get_context(21).data.engagement_type == "private"`.
3. Actual: `bb_get_context(21).data.data.engagement_type == "private"`.
4. `mcp_server.py` pops `program_id` and sends `{"data": args}` even though `args` still contains the schema's `data` property. The API then correctly stores that wrapper.

## Proposed change
In the canonical MCP bridge source, send `{"data": args["data"]}` for `bb_save_context`, regenerate provider harnesses if generated copies are affected, and add a round-trip API/MCP regression check.

## Acceptance checks
- [x] A save/get round trip returns exactly one `data` layer.
- [x] Existing callers following the published tool schema remain compatible.
- [x] Claude, Codex, and OpenCode parity verified when applicable.

## Implementation
- `mcp_server.py` now passes the schema's `data` object directly to the API.
- `tests/test_api.py` covers a save/get round trip through MCP dispatch and the real Flask API.
- All providers use the same root MCP bridge through `scripts/run_bb_huge_mcp.py`; no generated copy required regeneration.

## Verification
- `python scripts/sync_codex_harness.py --check`: up to date (236 files).
- `python scripts/sync_opencode_harness.py --check`: up to date (46 files).
- `.venv/bin/python -m unittest tests/test_api.py -v`: 31 passed.
- `.venv/bin/python -m unittest tests/test_harness_behavior.py tests/test_harness_parity.py -v`: 38 passed.
- `.venv/bin/python scripts/harness_doctor.py --json`: provider and generated-harness checks passed; the optional global Codex MCP registration is missing or mismatched.
- Full suite: 195 tests ran with one unrelated pre-existing failure in `test_notifications.DiscordFindingNotificationTests.test_finding_embed_adapts_tone_and_keeps_full_schema`; the focused failure reproduces with no diff in its implementation or test files.

## Progress
- 2026-09-15: Report created. Existing program 21 context was corrected through the underlying API. Operator notice: `463a02b4b93d43c3be129efb0a0ad569`. Next: operator review.
- 2026-09-15: Root-cause fix and regression coverage implemented on `fix/bb-save-context-double-wrap`; relevant API and provider parity checks pass. Status: shipped.
