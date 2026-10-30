---
title: mcp_server import redirects sys.stderr, hiding unittest failures
status: shipped
provider: all
reported: 2026-09-13
inbox_id: none
---

# mcp_server import redirects sys.stderr, hiding unittest failures

## Goal
Test failures must always be visible on the terminal so a "validation passed"
checkpoint cannot be false. Importing `mcp_server` must not hijack the caller's
stderr.

## Impact
`mcp_server.py` redirected `sys.stderr` to `mcp_server.log` at **import time**.
Any test module that imports it (`tests/test_harness_behavior.py`) sent the
entire unittest report — dots, failures, tracebacks, `FAILED (failures=1)` — to
the log file, leaving the terminal empty with a bare non-zero exit. A prior
opencode session ran `python -m unittest`, saw clean/empty output, and recorded a
`validation:full-suite ... passed` continuity checkpoint while **three tests
were actually red** (`test_25_continuity_context_reaches_every_provider_and_initializer`,
`test_generated_harnesses_not_stale`, `test_project_discovery_and_opencode_mcp_contracts`).
Silent false-green validation is the worst kind of harness failure.

## Reproduction and evidence
1. `python -m unittest tests.test_harness_behavior` → empty output, exit 1.
2. Expected: the failing test and traceback print to the terminal.
3. Actual: output landed in `mcp_server.log` (`sys.stderr = open(_LOG_FILE, "a")`
   at module top, line ~37). `python -m pytest` showed the failure because it
   captures differently.

## Proposed change (shipped)
Moved the `sys.stderr = open(_LOG_FILE, ...)` redirect out of module scope into
`main()`, so it only fires when running as the MCP server (`__main__`), never on
import. Runtime behavior for the actual stdio server is unchanged.

Related fix: `scripts/sync_opencode_harness.py` baked `sys.executable` into the
generated `.opencode/config.toml` MCP command, so `--check` falsely reported stale
whenever a different interpreter (e.g. a venv) regenerated. Now emits the stable
`/usr/bin/python3`, matching the hook commands.

## Acceptance checks
- [x] `python -m unittest tests.test_harness_behavior` prints failures/results.
- [x] `python -m unittest discover -s tests` and `pytest tests/` both green (89/89).
- [x] `python3 scripts/sync_opencode_harness.py --check` passes under venv and system python.
- [x] opencode/opencode/OpenCode parity verified (`sync_*_harness.py --check`).

## Progress
- 2026-09-13: Root-caused during a resume of opencode's session; fix shipped in the
  same session (mcp_server.py + sync_opencode_harness.py) with tests green. Next:
  operator review + authorization to commit.
