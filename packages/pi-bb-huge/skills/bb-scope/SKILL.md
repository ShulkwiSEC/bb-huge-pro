---
name: bb-scope
description: Interpret an operator-provided bug bounty scope, exclusions, authorization expiry and owned-account boundaries. Use before browser navigation, proxy replay, new host selection, scope refresh or reviewing whether supplied evidence belongs to the engagement.
---

# BB Scope
Read `.pi/bb.json` through the current workspace context. Keep program identity, authorization reference, exact include/exclude rules, time limits and permitted accounts separate. Never write this configuration through model tools or approve it yourself.

Use `bb_scope` for each explicit HTTP(S) URL. A wildcard subdomain rule does not include its apex. HTTPS is the default scheme; nondefault ports and path-limited scopes must be explicit. Exclusions take precedence. Expired authorization, embedded credentials and ambiguous encoded paths are not automatically accepted.

A successful check does not authorize a test method, third-party identity provider, redirected host, subresource, opaque Caido request ID, data export or destructive operation. Read the actual program policy and observe redirects. Stop at unknown ownership. Do not broaden the allowlist to silence a failure.

Produce a scope note with authorized assets, excluded dependencies, account ownership, allowed activity, expiry, evidence source and unresolved ambiguities. Capture it with `bb_evidence`. Use the scope note in every delegated review. Local analysis can continue while an external action remains unapproved.
