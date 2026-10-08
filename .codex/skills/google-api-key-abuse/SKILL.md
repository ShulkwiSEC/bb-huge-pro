---
name: google-api-key-abuse
description: >
  Full attack battery for a discovered Google/Firebase API key (AIza...). Use when a
  Google API key, Firebase web config, google-services.json, firebaseio.com /
  firebasedatabase.app URL, identitytoolkit endpoint, Firestore endpoint, Gemini API key,
  or `AIza[0-9A-Za-z\-_]{35}` pattern turns up in APK strings, JS bundles, mobile manifests,
  plists, recon output, or a report. Covers every attack that one key enables — open
  Realtime Database read/write, Firestore access, anonymous and email signup abuse,
  authenticated escalation via minted idTokens, password-reset/email enumeration, Remote
  Config exposure, and Gemini/Text-to-Speech billing abuse — with exact endpoints,
  true/false-positive signals, and severity per attack.
---

# Google API Key Abuse — Firebase/Google attack battery

## Core Posture

A Google `AIza...` key is a public project identifier, not a secret. The finding is never
"key found" — it is the **unauthorized capability the key unlocks**. Run the full battery
below against every discovered key, in order, and report only the attacks that return
unauthorized success. One key can enable a dozen attacks; each confirmed attack is its own
finding with its own severity.

## Attack Battery (run per key)

| # | Attack | Endpoint (all `?key=<API_KEY>` unless noted) | Unauthorized success signal | Risk |
|---|--------|---------------------------------------------|------------------------------|------|
| A | Project identification | `GET identitytoolkit.googleapis.com/v3/relyingparty/getProjectConfig` | 200 + `projectId`, allowed domains, enabled providers | LOW (recon primitive) |
| B | RTDB open read | `GET https://<project>(-default-rtdb).firebaseio.com/.json` | 200 + JSON data | CRITICAL |
| C | RTDB open write | `PUT .../bb_test_node.json` → 200 → DELETE to clean up | 200 on PUT | CRITICAL |
| D | Anonymous signup | `POST identitytoolkit.googleapis.com/v1/accounts:signUp` `{"returnSecureToken":true}` | 200 + `localId`/`idToken`/`refreshToken` | HIGH |
| E | Email/password signup | same `accounts:signUp` with random email + password | 200 + `idToken` (no email verification) | HIGH |
| F | Authenticated DB/Firestore via minted token | RTDB `/.json?auth=<idToken from D/E>`; Firestore `Authorization: Bearer <idToken>` | 200 + data beyond the anonymous user's own record | CRITICAL |
| G | Firestore open access | `GET firestore.googleapis.com/v1/projects/<pid>/databases/(default)/documents/users` (and POST a test doc) | 200 + `documents[]` | CRITICAL |
| H | Password-reset trigger | `POST accounts:sendOobCode` `{"requestType":"PASSWORD_RESET","email":...}` | 200 (arbitrary email spam; `EMAIL_NOT_FOUND` vs 200 = account enumeration) | MEDIUM |
| I | Verification-email trigger | `POST accounts:sendOobCode` `{"requestType":"VERIFY_EMAIL","idToken":...}` | 200 | MEDIUM |
| J | IdP signin probe | `POST accounts:signInWithIdp` with an invalid Google token | 200 = broken validation; `INVALID_IDP_RESPONSE` = properly validating (secure) | LOW |
| K | Remote Config fetch | `POST firebaseremoteconfig.googleapis.com/v1/projects/<num>/namespaces/firebase:fetch` `{"appId":...,"appInstanceId":"required_but_unused_value"}` | 200 + `state != NO_TEMPLATE` (config values may hold secrets) | MEDIUM |
| L | Gemini AI generation | `POST generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent` | 200 + `candidates` (billing abuse) | HIGH |
| M | Text-to-Speech | `POST texttospeech.googleapis.com/v1beta1/text:synthesize` | 200 + `audioContent` (billing abuse) | MEDIUM |

Run the battery mechanically with `scripts/firevault_keycheck.py -k <KEY>` (derived from
FireVault) — it executes A–M, prints JSON, classifies risk, and cleans up its own RTDB
write test.

## Assessment Loop

1. **Harvest** every `AIza[0-9A-Za-z\-_]{35}` key plus companion artifacts: RTDB URLs
   (`<x>.firebaseio.com`, `<x>-default-rtdb.<region>.firebasedatabase.app`), app IDs
   (`1:<number>:android:<hash>`), `projectId`s, storage buckets, and
   `firebase-adminsdk-...@<project>.iam.gserviceaccount.com` strings — from APK strings
   (`apktool` + `strings`), `google-services.json`, JS bundles, and plists.
2. **Identify** (attack A): resolve `projectId`/display name; the project config's
   `authorizedDomains` and provider list steer the next attacks.
3. **Derive** missing URLs: no RTDB URL given → try `https://<projectId>-default-rtdb.firebaseio.com`
   plus the regional `.firebasedatabase.app` hosts and the `getProjectConfig` bucket.
4. **Battery** B→M with the script, then manually reproduce each reported success with a
   raw request/response pair as evidence.
5. **Escalate**: chain every confirmed attack to maximum impact before reporting.

## High-Value Cues

| Cue | Ask |
| --- | --- |
| Anonymous signup works (D) | What does its idToken reach (F/G)? Other users' records? |
| RTDB/Firestore 200 (B/C/F/G) | Whose data? One sample record proves the class — never bulk-dump |
| Remote Config 200 (K) | Do config values embed third-party keys, internal hosts, or flags? |
| 403 "referrer/IP restriction" | Retry from an allowed browser origin — curl being blocked ≠ secure |
| Admin SDK string present | Is a service-account **private key** (not just the email) exposed? That is project takeover, a separate critical |
| Gemini/TTS 200 (L/M) | Direct financial impact — billable API spend on someone else's project |

## Chain Algebra

- D/E → minted `idToken` → F/G cross-user reads = **mass data breach** (P1).
- C write → poison config/flags consumed by mobile/web clients = **client-side compromise / fraud**.
- H against known emails = **account enumeration**; spam arbitrary inboxes = **email bombing**.
- K → leaked internal endpoints/keys inside config = pivot to new surface.
- B on a user-bearing tree = **mass PII exposure** (P1/P2).
- Service-account private key JSON = **full Firebase/GCP project takeover** (report immediately, highest class).

## Verification Discipline (FP tribunal)

- Key existence alone is **never** a finding; Google ships Firebase web keys in every client by design.
- B/C/G secure signals: `401`/`403 PERMISSION_DENIED` = rules enforced. D/E secure signal:
  `400 OPERATION_NOT_ALLOWED` = provider disabled. J secure signal: `INVALID_IDP_RESPONSE`.
- A 200 from RTDB/Firestore must return **real project data** (not an empty `{}` the rules
  allow on a test path) — capture the data sample as evidence.
- Write proof (C/G-POST) must use a fresh test node, then DELETE it in the same session;
  never touch existing nodes.
- Respect key restrictions: an HTTP-referrer-restricted key failing from curl must be
  retested in-browser from an allowed origin before calling the battery negative.
- One verification email maximum (H/I); identitytoolkit quotas are tight — keep total
  battery traffic under 10 req/s per project.

## References

Read `references/advanced-methodology.md` for per-attack raw requests, payload bodies,
response parsing, evidence requirements, and remediation wording. Extract keys from mobile
artifacts with [mobile-security](../../../.codex/skills/mobile-security/SKILL.md); assess surrounding API
surface with [api-security](../api-security/SKILL.md); log confirmed results through the
bb-huge playbook `google-api-key-assessment`.
