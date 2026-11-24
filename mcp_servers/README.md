# MCP servers

The bb-huge MCP server itself is `mcp_server.py` at the repository root. This folder holds extra, platform-specific servers.

Tracked here: `inspectiv-mcp`, `postimages-mcp` and `webhook`.

Not tracked: `bugcrowd-mcp`, `intigriti-mcp`, `yeswehack-mcp`. They are third-party servers cloned for local use, and they were
committed once as empty submodule pointers, which broke recursive clones. They are ignored now. If you want them, clone
them next to the others. The Bugcrowd one's README points to https://github.com/mohdhaji87/Bugcrowd-MCP. Check each project's
license before you redistribute it, and don't commit a `.venv` or a `.env` from inside them.

`h1-brain` is also ignored on purpose.
