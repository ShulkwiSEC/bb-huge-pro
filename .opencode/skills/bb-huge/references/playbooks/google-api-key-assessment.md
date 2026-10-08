# Playbook: google-api-key-assessment

**Goal:** squeeze every unauthorized capability out of a discovered Google/Firebase API key
(`AIza...`) — one key can enable a dozen attacks; each confirmed one is its own finding.
**Owner:** lead dispatching exposure/auth/api hunters.

## Preconditions
- A `AIza[0-9A-Za-z\-_]{35}` key (plus, ideally, companion artifacts: RTDB URL, app id
  `1:<num>:<platform>:<hash>`, projectId) harvested from APK strings, `google-services.json`,
  JS bundles, or recon output (from new-target-triage / js-recon-hunter / mobile review).
- Key provenance recorded: file + line where it was found — required evidence later.

## Stages
1. **exposure-hunter** — harvest the full artifact cluster around the key (RTDB hosts,
   Firestore project, storage buckets, app ids, `firebase-adminsdk-*` service-account
   strings). If a service-account **private key JSON** is present anywhere, stop this
   playbook and file GCP project takeover directly.
2. **auth-hunter** — run attacks D/E/H/I/J (Identity Toolkit): anonymous signup,
   email/password signup, sendOobCode triggers, IdP probe. Bank any minted `idToken`.
3. **api-security-hunter** — run attacks B/C/F/G/K/L/M with the vendored battery:
   `python3 .opencode/skills/google-api-key-abuse/scripts/firevault_keycheck.py -k <KEY>
   --rtdb-url <url> --app-id <id> --out <workspace>/evidence/<target>/firevault.json`,
   then manually reproduce each reported success as a raw request/response pair.
4. **confirm-and-report** — one finding per confirmed attack, severity per the skill's
   severity map, chain via Chain Algebra before writing.

Full attack definitions (A–M), raw requests, and FP signals live in
`.opencode/skills/google-api-key-abuse/` (SKILL.md + references/advanced-methodology.md) —
load that skill, do not reimplement its battery.

## Rules
- The key alone is never the finding; report the unlocked capability.
- Non-destructive: fresh `bb_test_<ts>` node for write proofs, DELETE in the same session,
  one sendOobCode email maximum, no bulk data dumps — one sampled record proves the class.
- Restriction-aware: a 403 "referrer/IP restricted" key is retested from an allowed origin
  before the battery is called negative; record which attacks were restriction-blocked.
- ≤10 req/s per project; identitytoolkit quotas are tight.

## Aggregation
Confirmed B/C/F/G → mass data exposure / client compromise (P1–P2). D/E chained with F/G
→ signup-to-data-read escalation. H enumeration oracle, K config secrets, L/M billing
abuse → their own findings. All → **confirm-and-report**.

## Stop conditions
- `API_KEY_INVALID` on attack A, or every battery attack returns its documented secure
  signal (401/403 PERMISSION_DENIED, OPERATION_NOT_ALLOWED, INVALID_IDP_RESPONSE,
  NO_TEMPLATE) from an unrestricted context → record the negative with the key
  fingerprint and move on.
