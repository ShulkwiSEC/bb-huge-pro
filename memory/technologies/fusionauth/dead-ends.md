## HS256 alg advertised ≠ exploitable (7shifts, 2026-10-12)
FusionAuth `id_token_signing_alg_values_supported` always lists HS*+RS*+ES* globally; it is NOT per-client. Exploitability hinges on the RP + `oauthConfiguration.clientAuthenticationPolicy` for that client.
Probe: `POST /oauth2/token` with valid client_id + no client auth. `401 invalid_client / client_authentication_missing` => policy=Required => CONFIDENTIAL => HS256 forgery needs the server-side secret (hunt public sources; typically none).
`401 invalid_request`(code missing) or success path => secret NOT required => forge HS256 and test introspect.
JWKS is RSA-only; HMAC keys never published. Introspect: opaque tokens always `active:false`; JWT-shaped token + bogus client_id => `401 invalid_client_id` (client_id-existence oracle, low value).
Valid-vs-bogus client_id oracle also on /oauth2/authorize (bogus renders `invalid_client_id` in page HTML).
