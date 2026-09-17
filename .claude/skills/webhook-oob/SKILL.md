---
name: webhook-oob
description: Use bb-huge webhook.site endpoints when proof is blind, delayed, stored for another viewer, or otherwise asynchronous, including stored/admin-view XSS and blind SSRF, XXE, command injection, and SSTI. Provides callback attribution and evidence capture; use external collaborators only as fallback.
---

# Webhook OOB testing

Use a separate webhook for each bounded hypothesis or target feature. Give it a
specific label, the active `program_id`, your real provider identity in
`created_by`, and `finding_id` when one already exists. Do not reuse an endpoint
across unrelated programs or hypotheses.

Provision the receiver before browser troubleshooting or repeated blind probes
when a callback can answer the hypothesis directly. Prefer this durable,
program-scoped receiver over ad-hoc external services; use an external receiver
only when bb-huge is unavailable or does not support the required protocol.

1. Call `bb_create_webhook`, then `bb_generate_oob_payloads` with a unique,
   opaque `identifier` for the exact parameter and attempt being tested. Keep
   secrets, credentials, session material, and unrelated PII out of identifiers.
2. Send the generated payload only to the authorized in-scope target. Record
   which payload and input produced each identifier.
3. Call `bb_refresh_webhook` after the test, then
   `bb_list_webhook_callbacks`. Use a small bounded retry window appropriate to
   the target; do not poll indefinitely.
4. Call `bb_get_webhook_callback` for matching callbacks and inspect the full
   URL, source, headers, query, body, and raw provider data. Treat the unique
   identifier as attribution evidence; timing alone is weaker evidence.
5. Save a useful callback as an artifact from the portal before deleting noisy
   or disposable captures. Link retained evidence to the relevant finding when
   possible and redact secrets only in external-facing copies.

A callback proves that the tested system reached the endpoint. It does not by
itself prove response access, internal-network reach, data exfiltration, or a
reportable vulnerability. Classify the result by demonstrated capability and
impact: log a raw signal as an observation, a testable chain as a hypothesis,
and create a finding only after the attack path and impact are reproducible.

If an endpoint expires or cannot refresh, create a fresh endpoint and repeat
only the affected bounded test. Preserve the prior evidence and identifier so
the new attempt remains distinguishable.
