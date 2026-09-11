---
name: f5-dosl7-js-challenge
description: F5 BIG-IP/Shape "DOSL7" JS anti-bot interstitial defeats curl/httpx/katana-headless; solve with full Chrome --virtual-time-budget.
metadata:
  type: feedback
---

When a host returns a 200 HTML page containing `window["bobcmn"]`, `/TSPD/` script
src, `failureConfig`, or a "DOSL7.challenge support id" string, it is an F5 BIG-IP /
F5 Distributed Cloud (Shape) JavaScript anti-bot challenge, not the real content.
This is a harder cousin of the [[feedback_cloudflare_ua]] block: a browser UA alone
does NOT bypass it because it requires JS execution + a meta-refresh reload.

**Why:** curl, PD httpx, and even `katana -headless` (both bundled chromium and
`-system-chrome`) return 0 crawled URLs against it — katana doesn't wait for the
challenge JS to run and reload, so it only ever sees the interstitial. nuclei behind
it gets the same challenge HTML for every template → 0 matches (not a real "clean"
result).

**How to apply:** render with real Chrome and a virtual-time budget so the challenge
solves and reloads, then dump the settled DOM:
`google-chrome --headless=new --no-sandbox --disable-gpu --virtual-time-budget=20000 --user-agent="<browser UA>" --dump-dom "<url>"`.
Confirm success by grepping the output for real app markers and the absence of
`bobcmn`/`failureConfig`. Passive sources ([[feedback_js_bundle_route_extraction]],
waybackurls/gau) are unaffected by the challenge and remain the fastest surface map.
