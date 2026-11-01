# Android static-analysis notes (Everand pass, reusable)

## APK acquisition
- `apkpure.com` site 403s plain curl; `https://d.apkpure.com/b/APK/<pkg>?version=latest` works (UA set), 302 → winudf.com real bytes. Delivery for AAB-based apps = **base APK only: no lib/*.so** (native secrets like Scribd's NASI api_sig not extractable this way).
- jadx 1.5.6 (GitHub release zip, needs Java) decodes manifest+resources even before sources finish.

## Scribd/Everand string obfuscator (v16.27)
- Secrets are `se0.a(cipherList, keyList)` / `re0.a(...)` = cycling-key XOR → UTF-8. Keys: `defpackage/se0.java` + `re0.java` (64 ints each, contain named constants: SettingsTopFragment VIEW_TYPE_*=104..108, zendesk HTTP_*=201/203/204/206, gms measurement MODULE_VERSION=185, joda HOURS_PER_WEEK=168, okhttp PAYLOAD_SHORT=126).
- Cipher lists: `dg5.j(...)` in com.scribd.app.build.BuildConfig, defpackage/s9h, vrg, dgf.
- **Pitfall:** bare `numValueOf`/`numValueOf2` locals inside `dg5.j` are method-specific: =185 (ModuleDescriptor) in getSurvicateWorkspaceKey, =126 (PAYLOAD_SHORT) elsewhere. Mis-resolving corrupts exactly one output byte — the tell is one non-hex/odd byte in an otherwise clean hex/UUID string.

## Everand edge behavior (Fastly/Varnish, www.everand.com)
- synth-406 (empty body, `X-Served-By: cache-*`) on **normalized** `/api/v[0-9]/…` prefix: %XX decoded, `//` collapsed, dot-segments stripped, `X-Original-URL` ignored. `/api/` other prefixes and `/API/vX/` case-variants pass to origin → SPA 404 "Page not found | Everand" (49759 bytes). Origin has NO /api/v2 or /api/v3 route (Rails env behind web tier); real API = api.scribd.com (OOS for Everand program).
- Do not re-run /api/v2/ or /api/v3/ replay on www.everand.com (obs 533 + 542).

## Tooling pitfalls
- curl `-b <file>` with a raw one-line `k=v; k2=v2` string fails: `curl: (100)` — cookie engine expects Netscape format; use `-H "Cookie: …"` instead.
- curl silently normalizes `/./` and `//` in URLs unless `--path-as-is`.
- `keytool -printcert -jarfile` says "Not a signed jar file" on APKPure AAB-split APKs — cert fingerprint comes from assetlinks.json instead.

## App Links
- `*.everand.com` assetlinks delegates handle_all_urls to com.scribd.app.reader0 + .nightly (cert 30:54:EC:…:F5) and .dev (7F:76:31:…:3B); autoVerify in manifest covers /book/, /user/, /checkout, /oauth/login etc.
- Auth0 custom scheme `everand://auth.scribd.com/android/com.scribd.app.reader0/callback` — code squatting OOS per Everand program rules.
