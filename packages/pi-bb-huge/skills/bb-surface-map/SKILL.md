---
name: bb-surface-map
description: Convert supplied HAR files, endpoint lists, application notes and code observations into a deduplicated asset graph and a small set of evidence-backed hypotheses. Use for initial mapping, recon handoffs, coverage comparison or identifying missing observations.
---

# BB Surface Map
Inspect existing local observations before considering further collection. Normalize an asset by scheme, host, port, method and route template; preserve the original request artifact separately. Do not store credentials, unique customer values or whole response bodies as graph keys.

Use `bb_memory(action="put", layer="asset")` for hosts, endpoints, application roles and observed features. Provide `source` as an evidence digest or explicit local artifact reference. Use `confidence="observed"` only for directly observed data. Store inferences in `layer="exploration"`, then link them to assets.

Compare at least two plausible interpretations of a surprising response. Separate missing coverage, ordinary product behavior and suspected security boundaries. A scanner label, reflected string or reachable endpoint is not a verified vulnerability.

Maintain two or three different routes using `bb_routes`, prioritizing information gain and relevance to the program. Return a compact coverage narrative, observed assets, uncertainties and one bounded next observation per route. Do not invent tool execution or launch bulk scans.
