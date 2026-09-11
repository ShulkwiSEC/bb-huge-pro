---
name: ccc-verint-apk-recon
description: CCC Verint TeamView Android app (com.verint.teamview) is DexProtector-packed and a generic user-URL-driven Verint WFO client; static business-logic recovery is blocked.
metadata:
  type: project
---

CCC Verint TeamView (bb-huge program 14, Bugbounty.sa, mobile). APK `com.verint.teamview`
v1.8.21 (vc 398), sha256 8ef41059...3182d1, pulled from apkpure (apkeep is a Rust tool,
not pip; `d.apkpure.com/b/APK/<pkg>?version=latest` gave a valid APK).

**Why static logic recovery is blocked:** app is packed with Licel **DexProtector**.
Application class is `.app.ProtectedMyApplication`; real DEX + native libs are encrypted
in `assets/assets.dat` (6.6MB high-entropy) + `assets/ict.dat`; outer dex `com/verint`
tree contains ONLY ProtectedMyApplication loader stubs; APK has zero `lib/*.so`. So no
Retrofit/OkHttp/verintsdk/firebase impl is decompilable — jadx/apktool only yield the
manifest, resources, and loader.

**Architecture:** generic Verint Cloud WFO client. Backend host is NOT hardcoded — the
user/admin types the WFO server URL at login ("Server URL prefix", "Enter URL from your
admin"). That is why in-scope `mobile-wfo.ccc.sa.com` (DNS-dead) never appears as a code
string. OAuth/SSO callback deep link: `com.verint.teamview://oauthredirect`
(RedirectAuthorizationUriActivity, verintsdk). Firebase config in strings.xml
(project `firebase-team-view`, RTDB `fir-team-view.firebaseio.com`, AIza… key) is
**Verint vendor infra shared across all customers — treat as out of scope** for the CCC
program unless operator says otherwise.

**How to apply:** don't burn time trying to grep endpoints out of this APK — they're
packed. To recover real API paths you need dynamic analysis (Frida/emulator) against a
live WFO instance, which is blocked while mobile-wfo.ccc.sa.com has no A record. Net-sec
config is strict (cleartext off, no user-CA trust, bundled Sectigo anchor); exported
components are benign (splash launcher, OAuth redirect, Pendo gate, permission-guarded
Firebase/profile receivers). See [[js-bundle-route-extraction]] for the analogous
"logic isn't in the shell" pattern.
