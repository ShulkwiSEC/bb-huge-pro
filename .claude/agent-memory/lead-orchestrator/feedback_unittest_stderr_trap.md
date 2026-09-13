---
name: feedback-unittest-stderr-trap
description: Verify tests with pytest or check exit codes; python -m unittest can silently swallow failures when a test imports mcp_server
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 7be9b693-a83d-42c8-afe2-89c8030ea9ea
  modified: 2026-09-13T11:24:05.706Z
---

`python -m unittest` on a module that imports `mcp_server` produced EMPTY terminal
output with exit 1 — a Codex checkpoint recorded "validation passed" while 3 tests
were red. Root cause: `mcp_server.py` redirected `sys.stderr` to `mcp_server.log`
**at import time**, so the unittest report went to the log, not the terminal.

**Why:** a silent false-green validation is the worst harness failure — it made a
completed-mission checkpoint lie.

**How to apply:** trust a green run only from `pytest tests/` (or check the exit
code, not just stdout). Fixed 2026-09-13 by moving the stderr redirect into
`main()` (fires only under `__main__`). Also fixed `scripts/sync_codex_harness.py`
which baked `sys.executable` into `.codex/config.toml` — now emits stable
`/usr/bin/python3` so `--check` is deterministic across interpreters/venvs.
See [[reference-oh-my-ctf-prior-art]] and harness-feedback report
`memory/inbox/harness-feedback/2026-09-13-unittest-stderr-swallow.md`.
