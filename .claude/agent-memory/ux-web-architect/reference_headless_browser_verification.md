---
name: reference-headless-browser-verification
description: pip playwright's driver is broken in this environment (missing node cli.js) — use the npm playwright-core install at /tmp/bb-playwright with system /usr/bin/chromium instead.
metadata:
  type: reference
---

`pip show playwright` resolves to `/usr/lib/python3/dist-packages/playwright` but its Node driver
is missing (`Error: Cannot find module '/usr/share/nodejs/playwright/cli.js'`) — the Python API is
unusable as installed. `python3 -m playwright install` was not attempted/needed because a working
alternative already exists on disk.

**How to apply:** For any live-browser verification task in this repo, drive Chromium from Node
directly instead of Python:

```js
const { chromium } = require('/tmp/bb-playwright/node_modules/playwright-core');
const browser = await chromium.launch({ executablePath: '/usr/bin/chromium', args: ['--no-sandbox'] });
```

`/tmp/bb-playwright` (and sibling `/tmp/bb-recon-ui.*`) already has `playwright-core` installed via
npm — reuse it rather than reinstalling. Log in the same way the app does: `POST /login` with
`dev_key` via curl, read the `bb_huge_session` cookie value out of the `-c` cookie jar (Netscape
format), and `context.addCookies([{name:'bb_huge_session', value, domain:'127.0.0.1', path:'/'}])`
before navigating — session auth, not per-user, so this one cookie is sufficient for any page.

See also [[reference_fullpage_screenshot_scroll_quirk]] for a scroll-measurement trap once the
browser is up.
