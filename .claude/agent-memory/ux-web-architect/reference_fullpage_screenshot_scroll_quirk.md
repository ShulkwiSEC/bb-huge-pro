---
name: reference-fullpage-screenshot-scroll-quirk
description: base.html's html,body CSS makes body (not documentElement) the real scroll container — Playwright full_page screenshots and window.scrollTo silently miss content below the first viewport.
metadata:
  type: reference
---

`app/templates/base.html` sets `html, body { overflow-x: hidden; ... height: 100%; }` with no
explicit `overflow-y`. Per the CSS Overflow spec, setting `overflow-x` to something other than
`visible` while `overflow-y` is left `visible` forces the browser to compute `overflow-y: auto` on
both `html` and `body`. Net effect: **`body` becomes its own independent scroll container**, while
`document.documentElement.scrollHeight` stays pinned to the viewport height (e.g. 900px) even when
the page is genuinely taller.

Consequences for browser-based verification of any bb-huge page taller than one viewport:
- `page.screenshot(full_page=True)` in Playwright measures via `documentElement` and **silently
  truncates** — you get a correctly-sized image but everything past the first viewport renders as
  flat background color, with zero error or warning.
- `window.scrollTo(...)` / `document.documentElement.scrollTop = N` do nothing.
- The fix for verification: scroll the element that actually has the overflow —
  `page.evaluate("document.body.scrollTop = N")` — then take a normal (non-full-page) viewport
  screenshot. Repeat at increasing scrollTop values to cover a long page.

**Why:** Burned significant time during `/programs/<id>` detail-page verification (2026-09-18)
diagnosing what looked like a rendering bug (`.danger-zone` had a real, non-zero
`getBoundingClientRect()` and `display: block` but was pixel-identical to background in every
screenshot) before tracing it to this pre-existing, repo-wide CSS scroll quirk — not something
introduced by that session's template changes.

**How to apply:** Whenever using Playwright (or any headless browser tool) to verify a bb-huge web
template that might exceed one viewport's height, always scroll via `document.body.scrollTop`, not
`window`/`documentElement`, and never trust a `full_page=True` screenshot's apparent completeness
at face value — cross-check `document.body.scrollHeight` vs what actually appears in the image.
See also the operator's own note that this portal's Jinja `TEMPLATES_AUTO_RELOAD` is off
(`run.py`, tied to `FLASK_DEBUG`), so a stale server process is a separate, unrelated trap — kill by
PID (`ss -ltnp` to find the real listener) rather than `pkill -f "python run.py"`, since process
argv can read `python3 run.py` and not match that pattern.
