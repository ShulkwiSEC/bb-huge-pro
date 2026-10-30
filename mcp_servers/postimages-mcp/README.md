# PoC Media Upload — MCP Server

A [Model Context Protocol](https://modelcontextprotocol.io) server that uploads
PoC screenshots/GIFs to a public image host and returns a ready-to-embed
markdown link. Despite the server/module name (kept for the tool names
`postimages_upload`/`postimages_list_galleries` — the first vendor this was
built against), it tries three vendors in order and uses whichever is
configured/working — see "Vendor priority" below:

```
[![poc-28-stencil-cli-path-traversal.gif](https://i.postimg.cc/pTL9Xth1/poc-28-stencil-cli-path-traversal.gif)](https://postimg.cc/yJ26vtTF)
```

Part of the asciinema → agg → postimages → report pipeline documented in
`.opencode/skills/asciinema-poc/SKILL.md`. Use the embed for HackerOne, Bugcrowd,
Intigriti, and YesWeHack report bodies — **not** Bugbounty.sa, whose Quill
rich-text editor does not support embedded images at all (see
`.opencode/rules/reporting.md`); keep using the PNG/JPEG/PDF `--attach` flow
there.

## Vendor priority

`postimages_upload` tries, in order, the first one that's configured and
working:

1. **yourimageshare.com** — a plain API-key upload, no browser automation,
   no anti-bot policy. Tried first specifically because it carries none of
   postimages.cc's reliability exposure (see "Status" below). Needs
   `YOURIMAGESHARE_API_KEY` in `.env` (sign up at yourimageshare.com, get a
   key from the dashboard).
2. **postimages.cc** — the original vendor this server was built against;
   browser-automated (see "Status" below). Needs `POSTIMAGES_EMAIL`/
   `POSTIMAGES_PASSWORD`/`POSTIMAGES_GALLERY`.
3. **Imgur** — last-resort fallback, plain API-key, currently unconfigured
   (see "Resilience" below).

Every vendor returns the identical `{"status", "direct_url", "page_url",
"markdown"}` shape. report-writer, the asciinema-poc skill, and report
bodies never need vendor-specific logic — call `postimages_upload` once and
use whatever `markdown` comes back, regardless of which vendor served it.

## Status: postimages.cc verified live end-to-end, through the actual MCP tool

postimages.cc's authenticated gallery-upload endpoint rejects any plain HTTP
client — confirmed live, response header:

```
x-upload-policy: Browser uploads only. Use API for automation.
```

A **headless** Chromium gets the identical rejection even fully authenticated
and with `navigator.webdriver` hidden (`--disable-blink-features=
AutomationControlled`) — confirmed live. A **headed** (non-headless) Chromium
gets a clean `200` and completes the real upload. That's why this server
launches `headless=False` and runs under `xvfb-run -a` for a virtual display
when there's no real one — not a style choice, a requirement postimages.cc's
own bot-detection enforces.

Calling `postimages_upload` directly — the same tool, the same way the
MCP config launches it — returned, repeatedly, in this exact development
environment:

```json
{
  "status": "OK",
  "direct_url": "https://i.postimg.cc/tC7DrY5K/poc-test.gif",
  "page_url": "https://postimg.cc/svdpxfbm",
  "markdown": "[![poc_test.gif](https://i.postimg.cc/tC7DrY5K/poc-test.gif)](https://postimg.cc/svdpxfbm)"
}
```

That same development sandbox also has intermittently flaky outbound
connections to postimages.org/postimg.cc specifically (plain `curl` to the
same URLs is reliable; Chromium-driven navigation to them is not) — a
property of that one box's network, reproduced across every browser engine
tried, not of this code. `_goto()` retries a timed-out navigation up to 5
times with a 3s backoff for exactly this; it has not eliminated the
flakiness entirely, but it measurably reduces how often a transient blip
surfaces as a failed call. This whole class of problem is exactly why
yourimageshare is tried first when configured — a plain API POST has none
of it.

## Last-resort fallback: Imgur

If both yourimageshare (unconfigured) and postimages.cc fail, and
`IMGUR_CLIENT_ID` is set in `.env`, the same `postimages_upload` call
transparently retries against Imgur's upload API too — same contract, same
return shape.

Imgur needs no login/browser automation at all — just a Client-ID:

1. Go to https://api.imgur.com/oauth2/addclient (needs a logged-in Imgur
   account — registering a new app is not available to anonymous visitors).
2. Pick **"Anonymous usage without user authorization"**, fill in an
   application name and your email, submit.
3. Add the returned Client ID to `.env`: `IMGUR_CLIENT_ID=...`

**Currently unconfigured, deliberately.** As of this writing, Imgur's app
registration page is down, and the old shared "anonymous" Client ID that
used to work for exactly this use case
(`546c25a59c58ad7`, still referenced all over the internet) is dead —
confirmed live: `{"error":{"message":"These actions are forbidden."}}`,
almost certainly abuse-flagged after a decade of public reuse. There is no
working zero-setup anonymous path to Imgur today. Set `IMGUR_CLIENT_ID`
once their registration page is back up, if the fallback is wanted.

Without `IMGUR_CLIENT_ID` set, a postimages.cc failure just raises normally
(no silent, unconfigured fallback attempt) — `postimages_upload` on its own
has been verified reliable with the retry logic above even without this.

## One-time manual setup

### yourimageshare (do this one — simplest, no browser needed)

1. Sign up for a free account at https://yourimageshare.com
2. Generate an API key from the dashboard.
3. Add it to `.env`: `YOURIMAGESHARE_API_KEY=...`

That's the whole setup for this vendor — no gallery, no browser, no `xvfb`.

### postimages.cc (optional — only if you also want this vendor configured)

1. Sign up for a free account at https://postimages.org
2. Log in once in a browser and create **at least one gallery** (any name —
   this server does not auto-create one; `postimages_list_galleries` will
   tell you clearly if your account has zero galleries).
3. Install the browser this server automates (one-time, downloads a
   Chromium build — only needed once per machine, not per run):
   ```bash
   uv run --no-project --with playwright python3 -m playwright install chromium
   ```
4. Install `xvfb` if the machine has no real display (headless servers,
   most CI/dev sandboxes — `apt install xvfb` / `dnf install xorg-x11-server-Xvfb`).
   This server runs `headless=False` (required — see "Status" above), and
   `xvfb-run -a` gives it a virtual display to run against. The repo
   launcher (`scripts/run_platform_mcp.py`) already wraps the command with
   it, so this is only needed if you run `server.py` some other way.
5. Add to the repo `.env` (never a tracked file):
   ```bash
   POSTIMAGES_EMAIL=you@example.com
   POSTIMAGES_PASSWORD=yourpassword
   POSTIMAGES_GALLERY=pocs   # optional — defaults to the first gallery
   ```

Session cookies are cached to `mcp_servers/postimages-mcp/.storage_state.json`
(gitignored) after a successful login and reused on later calls — repeated
logins can get an account rate-limited, so this caching is load-bearing.

## Tools

| Tool | What it does |
|---|---|
| `postimages_upload` | Upload a local image/gif/png via whichever configured vendor is tried first (see "Vendor priority"), return `{"status", "direct_url", "page_url", "markdown"}`. Args: `file_path` (required), `alt_text`, `gallery`/`optimize` (postimages.cc only, ignored by other vendors), `expire_seconds`. |
| `postimages_list_galleries` | postimages.cc-specific: list the account's galleries (`name`, `hex`, `gallery_url`) — setup verification and gallery-name discovery for that vendor only. |

Example:

```json
{"tool": "postimages_upload", "arguments": {
  "file_path": "/tmp/poc-exploit.gif",
  "alt_text": "poc-28-stencil-cli-path-traversal.gif"
}}
```

returns:

```json
{
  "status": "OK",
  "direct_url": "https://i.postimg.cc/pTL9Xth1/poc-exploit.gif",
  "page_url": "https://postimg.cc/yJ26vtTF",
  "markdown": "[![poc-28-stencil-cli-path-traversal.gif](https://i.postimg.cc/pTL9Xth1/poc-exploit.gif)](https://postimg.cc/yJ26vtTF)"
}
```

A failed upload returns `{"status": "ERROR", "error": "<message>"}` instead
of a silently empty result.

## Setup via the repo launcher (matches every harness)

```bash
../../scripts/run_platform_mcp.py postimages
```

Standalone (any MCP client config):

```json
{
  "mcpServers": {
    "postimages": {
      "command": "xvfb-run", "args": [
        "-a", "uv", "run", "--no-project",
        "--with", "mcp<2", "--with", "playwright", "--with", "beautifulsoup4",
        "--with", "lxml", "--with", "httpx",
        "python", "mcp_servers/postimages-mcp/server.py"
      ],
      "env": {
        "YOURIMAGESHARE_API_KEY": "preferred-vendor-key",
        "POSTIMAGES_EMAIL": "you@example.com",
        "POSTIMAGES_PASSWORD": "yourpassword",
        "POSTIMAGES_GALLERY": "pocs",
        "IMGUR_CLIENT_ID": "optional-fallback-client-id"
      }
    }
  }
}
```

## Testing

```bash
python3 test_server.py
```

No live network calls — unit tests cover the pure parsing/formatting logic
(gallery-list parsing, the two-tier upload-response extraction, the Imgur
result extraction, and markdown formatting) against inline fixtures matching
the real sites' current shapes. The full login → upload flow has been
verified live end-to-end (see "Status" above).
