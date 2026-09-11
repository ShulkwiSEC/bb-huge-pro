---
name: zain-app-scope-dead-ends
description: Zain.App (bb-huge prog 15) — recurring low-confidence leads that are scope-dead or public-by-design; kill fast without re-testing.
metadata:
  type: project
---

Zain.App (program_id=15, Bugbounty.sa, scope = ONLY https://zain.app) is a thin
SSR Laravel shell; the exploitable logic lives on OUT-OF-SCOPE hosts. Two leads
recur and should be killed fast:

- **redirect_url on /{locale}/auth/login (obs #16):** reflection stays URL-encoded
  (`%22` preserved) → NO XSS breakout. The login form action is
  `https://app.sa.zain.com/en/auth/validate-login` (OOS), so the open-redirect
  *consumption* is off-host — confirming or chaining it needs the OOS host =
  scope-blocked. Open redirect alone is OOS per Zain policy anyway. Verdict: KILL
  (Q3 sink OOS + Q7 never-submit).
- **zain.app /{locale}/api/firebase-configs (obs #17):** returns the Firebase web
  config (apiKey/authDomain/projectId/appId), loaded by
  firebase-performance-standalone.js. Public by design → non-reportable regardless
  of body. KILL Q2/Q5.
- **/{locale}/api/quickpay/payment-methods (obs #17):** anonymous bill-pay catalog,
  gated only by a self-served `_token` + F5 cookie; returns payment-method catalog,
  no auth/victim/PII. Non-sensitive → KILL Q2/Q6.

**Why:** matches [[zain-app-recon]] — every state-changing action and API backend is
absolute-URL'd to app.sa.zain.com / digital-new-app.sa.zain.com (OOS). In-scope
surface is just GET-reflected SSR params, none of which break out.

**How to apply:** before spending time reproducing a zain.app lead, check whether the
sink/consumption is on an OOS *.sa.zain.com host — if so it's scope-blocked, not a
finding. Live testing note: zain.app is behind F5; after recon volume the source IP
gets a hard F5 ASM "Request Rejected / support ID" block (distinct from the DOSL7 JS
interstitial), so headless-Chrome capture may fail until the IP cools off — do not
escalate request volume to force it.
