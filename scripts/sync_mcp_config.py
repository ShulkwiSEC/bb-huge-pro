#!/usr/bin/env python3
"""Regenerate .mcp.json, .codex/config.toml, and .opencode/opencode.json's
``mcp`` section from .claude/mcp-catalog.json — the single source of truth
for which MCP servers are enabled (src/oh_my_ctf/config/mcp_catalog.py).

The dashboard's Settings page already calls this on every toggle, but the
catalog file itself can be hand-edited (adding a new server, fixing a typo)
without going through the dashboard — run this after doing that, the same
way scripts/sync_codex_harness.py and scripts/sync_opencode_harness.py are
run after hand-editing anything under .claude/.

Usage:
    python3 scripts/sync_mcp_config.py
    python3 scripts/sync_mcp_config.py --check   # exit 1 if any target is stale
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from oh_my_ctf.config import mcp_catalog as m  # noqa: E402

_TARGETS = (m.MCP_JSON_PATH, m.CODEX_CONFIG_PATH, m.OPENCODE_CONFIG_PATH)


def main() -> None:
    check = "--check" in sys.argv
    before = {p: p.read_bytes() if p.exists() else None for p in _TARGETS}

    m.sync_all()

    changed = [p for p in _TARGETS if (p.read_bytes() if p.exists() else None) != before[p]]

    if check:
        for p, prev in before.items():
            if prev is None:
                p.unlink(missing_ok=True)
            else:
                p.write_bytes(prev)
        if changed:
            print(
                "Not up to date: "
                + ", ".join(str(p) for p in changed)
                + ". Run without --check to fix."
            )
            sys.exit(1)
        print("MCP config is up to date.")
        return

    if changed:
        print("Updated: " + ", ".join(str(p) for p in changed))
    else:
        print("MCP config was already up to date.")


if __name__ == "__main__":
    main()
