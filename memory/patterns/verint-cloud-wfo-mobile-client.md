# Verint Cloud WFO mobile clients are packed, tenant-config generic apps

Recognition note for [[mobile-methodology]] hunting.

Apps like **Verint TeamView** (`com.verint.teamview`) are **generic Verint Cloud
WFO clients**: the user enters the tenant **server URL** + a WFO username supplied
by "your admin" at login. The in-scope backend host is therefore a **per-tenant
endpoint**, never a compiled constant in the APK.

- APK is **Licel DexProtector-packed** (Application = `ProtectedMyApplication`,
  high-entropy `assets.dat`/`ict.dat`, zero `lib/*.so`). All networking, auth,
  endpoints, storage logic is runtime-decrypted → **not statically recoverable**.
- Unpacked surface is typically clean: `network_security_config` with
  `cleartextTrafficPermitted=false`, no user-CA trust, `allowBackup=false`, no
  dangerous exported components. Only "secrets" are **Verint's shared vendor
  Firebase project** (`firebase-team-view`, sender `312881258493`) — vendor infra
  shared across Verint customers, **out of scope** for any single-tenant program,
  and unsafe to probe (touches other tenants).

**Implication:** if the in-scope tenant backend is unreachable (e.g. DNS-dead),
static analysis dead-ends and there is no in-scope surface to test. Don't
manufacture findings. Escalate for a reachable tenant/staging WFO URL + test WFO
account; real work needs emulator + **Frida runtime unpack** against a live host.
Only remaining static candidate is the OAuth custom-scheme deep link
(`<pkg>://oauthredirect`) — auth-code interception IF SSO lacks PKCE, but
unprovable without the live SSO flow.
