# BOPLA recognition: the response echoes the privacy flag it should enforce

When an API list/detail response returns a **per-object privacy/visibility flag**
(`is_public_profile_enabled`, `is_private`, `visibility`, `show_email`, ...) *alongside*
the very fields that flag is meant to gate, treat that as a live BOPLA lead
(OWASP API3:2023 / CWE-359), not just metadata.

- The flag's presence in the payload is **proof of intent**: the server holds the
  preference, so returning the gated fields when the flag is "off" is a
  property-level authorization failure, not "by design".
- Cheapest test: pull one page and correlate `flag=false` rows against whether the
  gated fields (name, email, gender, phone) are still populated. A mix of
  honored/ignored rows in one response is the smoking gun.
- **Listing/leaderboard/search endpoints** are the usual offenders: the per-user
  detail endpoint may honor the flag while an embedded user object in a list does not
  (fix belongs in the shared serializer, so check every endpoint embedding that object).
- Framing for triage: report as property-level authz / privacy-control failure. Use
  pagination only to show scale — do NOT call it "enumeration" (often an out-of-scope
  brute-force class) and do NOT harvest.
- Gender / demographic fields on a ranking are a strong "no legitimate purpose" angle.

Real hit: CoderHub `GET api.coderhub.sa/activity/{id}/leaderboard` returned
first/last name + gender for users with `is_public_profile_enabled=false`,
unauthenticated (bb-huge finding #5). Related: [[broken-object-level-authorization]] [[idor-vulnerability-hunting]]
