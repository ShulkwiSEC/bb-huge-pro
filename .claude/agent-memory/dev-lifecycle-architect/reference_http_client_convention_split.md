---
name: reference-http-client-convention-split
description: bb-huge has two outbound-HTTP conventions depending on the file, not one repo-wide standard
metadata:
  type: reference
---

`app/utils.py` (webhook delivery) and `mcp_server.py` use stdlib `urllib.request`
for outbound HTTP. `app/mailclient.py` uses `requests` (already in
requirements.txt). When adding a new outbound HTTP call inside `app/`, `requests`
is the reusable, already-installed choice — grep `app/mailclient.py` for the
precedent rather than assuming `urllib` is the house style just because
`utils.py`/`mcp_server.py` use it. `mcp_server.py` itself must stay on `urllib`
(zero extra runtime deps for the standalone MCP bridge process).

Used this when adding `app/cve_lookup.py` (NVD CVE lookup, see
[[project_cve_lookup_recon_enrichment]]): picked `requests` over porting the
source module's `aiohttp` dependency, since `requests` was already installed
and used elsewhere in `app/`.
