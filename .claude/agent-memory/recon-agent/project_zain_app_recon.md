---
name: zain-app-recon
description: Zain.App (bb-huge prog 15) backend *.sa.zain.com is IN SCOPE (2026-09-06); app.sa.zain.com anon bill-pay validate-info lookups + digital-new-app JSON API are the surface.
metadata:
  type: project
---

Zain.App bugbounty.sa program (bb-huge program_id=15). Original scope was ONE host
(https://zain.app, an SSR Laravel shell). **Scope expanded 2026-09-06** (operator inbox
87b58224919148c6a775dc2e77156bc0 "Already in scope"): the `*.sa.zain.com` backend hosts
are now IN SCOPE. zain.app just renders the HTML shell; all real logic is on sa.zain.com.

**Two distinct backend surfaces / two different F5 policies:**
- `app.sa.zain.com` — SSR Laravel (jQuery/pjax, `_token` CSRF, locale prefix /en /ar /ur).
  Behind the HARD F5 DOSL7 JS challenge (see [[f5-dosl7-js-challenge]]): plain curl to
  HTML *and to static .js assets* returns `Request Rejected` (F5 ASM) unless the challenge
  is solved. Chrome `--virtual-time-budget=25000 --dump-dom` solves the page challenge, but
  direct top-level nav to a `.js` URL is still ASM-rejected (JS only served as subresource
  w/ referer+cookie). Get bundles from Wayback (`web.archive.org/web/<ts>id_/...`) instead —
  app.js archived up to v=326 (Dec 2025), live is v=335.
- `digital-new-app.sa.zain.com` — real JSON API, NOT JS-challenged (softer F5). Returns real
  `{meta:{status},response}` envelopes. Auth model = device/session headers
  `x-agent` / `x-session` / `x-device` / `x-device-uid` / `x-device-uuid` (mobile-app style).
  CORS `Access-Control-Allow-Origin: *` + `Access-Control-Allow-Headers: *`.

**Anonymous bill-pay lookup endpoints (app.sa.zain.com, via app.js `makeRequest`):** POST
form-encoded to `/{lang}/api/...` with auto-injected `_token` from `#formGlobalCsrfToken`:
- `/en/api/quickpay/validate-info` — body `subscriber`+`line_type`(voice|data|fiber); returns bill data.
- `/en/api/contract-payment/validate-info` — body `contract`; returns
  `customer_info.account_number` + `customer_info.amount` + `payment_type`. **Anon IDOR
  candidate**: attacker-supplied contract/subscriber -> other holder's account#/amount/PII.
- others: `/api/pay-all-bills/{check-id,check-new-id,verify-id}`, `/api/bills-history/check-access`.
Wayback already leaked ~20 real account/subscriber/contract numbers + amounts (valid seed IDs);
do NOT brute-force (policy). **Price-manipulation candidate:** contract `amount` flows
client-side (validate-info -> URL param -> hidden form field) into `/en/contract-payment/save-config`.

**digital-new-app endpoints:** `/api/v1/{Landing,DynamicPage,ShopProduct}/Get`,
`/web/v1/Bill/download` (bill-download IDOR candidate), `/web/v1/media/{file,image}`,
`/web/v1/Auth/F5Blocked`.

**Egress caution:** earlier aggressive volume triggered an F5 ASM IP-wide hard block on
185.23.127.171. Throttle; one nuclei pass; on `Request Rejected` stop, don't retry.
