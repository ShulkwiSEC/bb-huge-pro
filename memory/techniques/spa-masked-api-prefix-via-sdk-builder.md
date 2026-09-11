# Resolving SPA-masked API prefixes via SDK URL builder

SPA fallback (200 text/html for API-looking paths) does not mean "no API on this host".
In the Nearpay admin bundle the live prefix was hidden one join away: `hHe(storeKey, midfix)`
builds `[storedBase, midfix, endpointPath]` — i.e. `{trust_url}/trust/admin/v1/apps`,
`{payment_url}/wallet/admin/tenant`. Both returned Bearer-gated 401 JSON once the midfix
(`trust/admin`, `wallet/admin`) was included.

Playbook: grep the bundle for `create({baseURL`, find the factory that joins stored config +
midfix + relative path, reconstruct the full path, probe once unauthenticated. A 401 JSON
(APIs) vs 200 HTML (SPA) discriminates live surface from router fallback in one request.

Related: [[../patterns/spa-fallback-vs-api-401]] (create if needed), program Nearpay iteration 1.
