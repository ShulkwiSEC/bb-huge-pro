# Fastly + Varnish + Envoy defensive behaviors (observed on Everand/www.everand.com, 2026-11-01)

Reusable edge fingerprint for any Scribd-family (or Fastly-fronted Rails/Next) target. Verify against the live edge before relying — config can change.

## Path-prefix synthetic 406
- VCL blocks the normalized, lowercase, case-sensitive `/api/v[0-9]/` prefix (proven for v2 AND v3) with a **synthetic 406**: empty body, `via: 1.1 varnish`, `cache-mrs`/`content-length: 0`, no `server: envoy`/`x-runtime` — origin never touched.
- Authenticated session cookies do NOT bypass. App-UA allowlists (ScribdApp/Everand mobile UAs) do NOT bypass.
- Fastly normalizes/decodes before matching: `//` lead, `/x/../`, `%2F`, `%61` all still 406 (`--path-as-is`).
- Differential that DOES reach origin: case variant `/API/v3/...` → Envoy → normal framework 404 (no route). No differential gets origin+route simultaneously.
- Localized subhosts (de./es.) share the same VCL.
- WAF signature also blocks standalone attack signatures in URLs AND JSON bodies: `alert(`/`prompt(`/`<svg`/`javascript:`/combined payload strings, `AND/OR`+numeric equality, `LIKE`, `ORDER BY`, `UNION SELECT`, `SLEEP(`/`pg_sleep`. Double-encoding (`%2527`, `%2541%254e%2544`) bypasses the edge and the framework decodes fully — always retest edge-blocked payloads double-encoded to separate edge-vs-app behavior.
- Bare `'`/`"` pass the edge (200) — quote-only probes are safe for app-layer testing.

## Host keying and caching
- Unknown `Host:` → **HTTP 421** Misdirected Request (strict host keying; Host-header poisoning impossible).
- Every HTML response: `cache-control: private, no-store` (or `max-age=0, private`) → nothing cacheable, no cache-poisoning surface. Only cacheable objects: static asset chunks (`max-age=86400`), which are header-insensitive.
- Edge serves HTTP/2 + HTTP/3; http→https 301.

## HTTP framing
- Edge parses `Transfer-Encoding` natively (TE-only chunked pipelining works, responses correctly paired). CL.TE probe splits AT THE EDGE (three distinct `X-Timer` request-service starts = three edge-serviced requests), not across a front/back parser boundary — not a desync. Detection-only CL.TE canaries will appear in a subsequent response's RSC/hydration JSON; resolve via X-Timer S-value analysis before calling it positive.

## Technique lesson (SQLi lane)
- `search` endpoints backed by Elasticsearch full-text treat injected SQL as literal search text (payload echoed decoded in the JSON response) — no SQL error, no boolean differential, `UNION SELECT` → total=0 (no results). Check response payload echo: decoded echo = search-engine backend, pivot away early.
