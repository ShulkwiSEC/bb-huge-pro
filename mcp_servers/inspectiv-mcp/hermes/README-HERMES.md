# Inspectiv × Hermes Agent

Run the Inspectiv MCP server inside [Hermes Agent](https://hermes-agent.nousresearch.com)
(Nous Research) so your Hermes sessions can discover Inspectiv programs, pull
scopes, export recon targets and file reports — from chat, Telegram, Discord,
scheduled jobs, or subagents.

Two pieces are installed:

1. **MCP server** — the same `server.py` this repo ships, registered in
   `~/.hermes/config.yaml` as a stdio server. Tools appear with the
   `mcp_inspectiv_` prefix (e.g. `mcp_inspectiv_get_program_scope`).
2. **Skill** — `inspectiv-bugbounty` in `~/.hermes/skills/`, which teaches the
   agent the workflows (discovery → scope → recon export → template-based
   report → dry-run → confirmed submit).

## Install

```bash
cd mcp_servers/inspectiv-mcp/hermes
./setup-hermes.sh
```

The script is idempotent and requires `uv` + a Hermes install. It will:

- copy `INSPECTIV_API_TOKEN` from the repo `.env` into `~/.hermes/.env`
  (chmod 600, never printed) — skipping if already present
- insert this block into `~/.hermes/config.yaml` under `mcp_servers:`
  (existing config and comments are preserved):

```yaml
mcp_servers:
  inspectiv:
    command: "uv"                       # resolved to your uv path
    args:
      - run
      - --no-project
      - --with
      - mcp<2
      - --with
      - httpx
      - --with
      - pydantic
      - python
      - <repo>/mcp_servers/inspectiv-mcp/server.py
    env:
      INSPECTIV_API_TOKEN: "${INSPECTIV_API_TOKEN}"   # resolved from ~/.hermes/.env
    idle_timeout_seconds: 900           # recycle after 15 min idle
    timeout: 60
```

- install the skill to `~/.hermes/skills/inspectiv-bugbounty/`
- run `hermes mcp test inspectiv` if the `hermes` CLI is on PATH

Then restart Hermes or run `/reload-mcp` in a session.

## Manual install

If you prefer to wire it by hand: add the block above to `~/.hermes/config.yaml`
(fix the `server.py` path), put `INSPECTIV_API_TOKEN=...` in `~/.hermes/.env`,
and copy `hermes/skill/` to `~/.hermes/skills/inspectiv-bugbounty/`.

Token from your Inspectiv researcher dashboard: **Settings → API Token**
(sent as `Authorization: Token <value>`).

## Using it

In any Hermes chat:

```text
What Inspectiv programs cover online food retail? Pull their scopes.
Export all bounty-paying Inspectiv scopes in bbscope format to ~/bb/targets/inspectiv.txt
Draft an Inspectiv report for the Chewy XSS we validated — show me the payload before sending
```

The skill enforces the submission safety flow: `submit_report` always runs with
`dry_run=true` first and only sends after you explicitly confirm in the
conversation. Hermes' stdio env filtering means the token is the only secret
the server process ever sees.

## Tool prefix reference

| Hermes tool | Inspectiv tool |
|---|---|
| `mcp_inspectiv_whoami` | token check + profile |
| `mcp_inspectiv_list_programs` / `..._list_all_programs` | program listing |
| `mcp_inspectiv_get_program_details` / `..._get_program_scope` | scope + bounties |
| `mcp_inspectiv_get_scope_bbscope_format` | bbscope-style export |
| `mcp_inspectiv_get_submission_template` | program report template + payload schema |
| `mcp_inspectiv_submit_report` | report submission (dry-run by default) |
| `mcp_inspectiv_list_submissions` / `..._get_payout_summary` | your activity |
| `mcp_inspectiv_call_custom_endpoint` | GET pass-through |
