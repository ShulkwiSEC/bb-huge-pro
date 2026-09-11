# Recon agent memory

- [katana scope-lock](feedback_katana_scope_lock.md) — default crawl scope is root-domain, not exact host; lock with `-fs fqdn` on single-host no-wildcard programs.
- [Cloudflare default-UA 403](feedback_cloudflare_ua.md) — Cloudflare-fronted 403 block page on default tool UA is a false alarm; retry with a browser UA.
- [CoderHub recon](project_coderhub_recon.md) — coderhub.tuwaiq.edu.sa is a static SPA shell; real API/auth logic is on out-of-scope api.coderhub.sa/core-api.tuwaiq.edu.sa/sso.tuwaiq.edu.sa.
- [bb-huge portal port](reference_bb_huge_portal_port.md) — portal API is on :5500 in this env, not the documented :5000 (that port is a different app).
- [recon tool availability](reference_tool_availability.md) — assetfinder/dnsx/gf/anew not installed here; real PD httpx is ~/.go/bin/httpx (PATH collision with python httpx CLI).
- [JS bundle route extraction](feedback_js_bundle_route_extraction.md) — for SPA+API-host targets, grep built JS bundles for routes; beats crawling a route-less API host.
- [Flagyard Platform recon](project_flagyard_recon.md) — SPA+Keycloak+SignalR shape, Cloudflare-Access-gated hosts, playat.* ephemeral instance pattern, apex domain reuse noise.
- [CCC Verint APK recon](project_ccc_verint_apk.md) — com.verint.teamview is DexProtector-packed + user-URL-driven Verint WFO client; static endpoint recovery blocked, needs dynamic analysis.
- [F5 DOSL7 JS challenge](feedback_f5_dosl7_js_challenge.md) — bobcmn/TSPD interstitial beats curl/httpx/katana-headless; solve with Chrome --virtual-time-budget, dump settled DOM.
- [Zain.App recon](project_zain_app_recon.md) — zain.app (prog 15) SSR Laravel shell; all forms/JS/API target OOS app.sa.zain.com & digital-new-app.sa.zain.com; only redirect_url reflects (encoded).
