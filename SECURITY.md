# Security policy

bb-huge handles API keys for bug bounty platforms, runs recon tools and hosts AI agents, so we take security seriously.
It is meant for **authorized testing only**.

## Reporting a vulnerability in bb-huge

**Please do not open a public issue for a security problem.**

1. Go to the **Security** tab of this repository and choose **Report a vulnerability** (a private advisory), or
2. if that is not available, open a Discussion asking for a private channel. Do not include details in it.

Include what you found, how to reproduce it, and the impact you expect. We aim to acknowledge a report within **3 days**
and to ship a fix or a mitigation for confirmed issues within **30 days**. We will credit you in the advisory unless
you prefer not to be named.

## In scope

- The portal (`app/`), its REST API and the MCP server (`mcp_server.py`, `mcp_servers/`)
- Authentication and session handling (`DEV_KEY`, cookies)
- Leaks of secrets: `.env` values, platform tokens, stored identities and sessions
- Bypasses of the **policy gate** or the **scope guard** (anything that lets a pipeline stage touch a host or run an active
  tool that the program rules or scope forbid). We treat these as high severity.
- Unsafe handling of tool output (path traversal, command injection through a crafted target or response)

## Out of scope

- Findings that need local access to a machine you already control
- Vulnerabilities in third-party tools that bb-huge calls (report those upstream)
- The deliberately vulnerable practice app in `gym/range/`
- Social engineering and denial of service against a self-hosted instance

## Running bb-huge safely

- Keep the portal on `127.0.0.1` unless you put real authentication in front of it.
- Never commit `.env`, `.mcp.json`, `instance/` or `programs/`. They are in `.gitignore`.
- Rotate any platform token you suspect has leaked.

## Supported versions

Only the latest commit on `main` is supported.
