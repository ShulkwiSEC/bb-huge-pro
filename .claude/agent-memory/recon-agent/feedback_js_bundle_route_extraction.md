---
name: js-bundle-route-extraction
description: for SPA-frontend + API-backend targets where the API host has no crawlable HTML, grep the built JS bundles for route strings instead of relying on katana/gau against the API host
metadata:
  type: feedback
---

When a target splits into a static SPA host (e.g. Netlify-hosted React/Vite
build) and a separate bare API host that returns 404/no-HTML on every path
(so katana/gau/waybackurls against the API host itself yield almost nothing),
the SPA's own JS bundles are the highest-yield endpoint-discovery source —
better than any crawler run against the API host directly.

**Why:** On [[project_flagyard_recon]], `katana -d 3` against `api.flagyard.com`
returned only 3 URLs (root, `/api`, `/ws`) because there's no server-rendered
HTML to follow links from. Downloading the main `index-*.js` bundle from the
SPA host and grepping it for path-shaped string literals and backtick
template-literal routes turned up 83 real API paths, including 51 ID-
parameterized routes (`/events/${e}/challenges/${t}/flag` etc.) — a much
larger and more actionable surface than the crawl.

**How to apply:**
1. From the katana/gau URL list of the SPA host, pull unique `/assets/*.js`
   (or equivalent build-output) filenames, prioritizing large bundles
   (`index-*.js` is usually the main chunk with most of the API client code)
   and any chunk whose name hints at an admin/privileged feature.
2. `curl` each bundle down once (passive, same intensity as loading the page
   normally — not a scan).
3. Extract candidate paths two ways and merge:
   - flat string literals: `grep -ohE '"/[a-zA-Z0-9_/-]{3,60}"' file.js`
   - template-literal routes with ID params: `grep -ohE '\`/[a-zA-Z0-9_/${}.-]{3,90}\`' file.js`,
     then normalize `${e}`/`${t}`/single-letter placeholders to a literal
     `{id}` marker before logging — the minified variable names are not
     meaningful and vary per build.
4. Drop obviously-too-generic hits (bare `"/"`, `` `/${x}` `` with no other
   context, `.css`/`.png`/font asset paths) before logging as endpoints —
   they're noise, not attack surface.
5. Also check for exposed source maps (`<bundle>.js.map`) before doing this
   by hand — if present, they give fully unminified route/variable names and
   make the grep step almost unnecessary. Expect a 403/404 on production
   builds (it was 403 here) but always check first, it's a one-line curl.
