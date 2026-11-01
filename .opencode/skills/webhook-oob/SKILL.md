---
name: webhook-oob
description: Provision and operate bb-huge OOB webhook endpoints for blind/async vulnerability testing. Covers when to create, how to label, payload generation, callback attribution, and promotion rules.
---

# Webhook OOB testing

## When to provision a webhook (trigger conditions)

Create a webhook endpoint **before** probing any of the following — do not probe first and then provision:

| Vulnerability class | Trigger signal |
|---|---|
| **Blind SSRF** | Parameter takes a URL, hostname, IP, or path that the server fetches (webhooks, file imports, URL preview, PDF render, avatar-from-URL, image proxy) |
| **Stored/admin-view XSS** | Injection point is stored and rendered in a context the attacker cannot directly observe (admin panel, email template, PDF export, webhook payload echo) |
| **XXE** | XML/SVG/DOCX upload or XML content-type accepted; external entity expansion may be possible |
| **Blind command injection** | OS command injection where output is not reflected (batch jobs, async image processing, log parsers) |
| **SSTI with deferred output** | Template injection in email, PDF, or report generation where result is not in the HTTP response |
| **DNS canary** | Any parameter that may resolve hostnames (Referer, Host, X-Forwarded-Host, email addresses, import URLs) |
| **Out-of-band SQLi** | DNS/HTTP exfiltration payloads for databases that support it (MSSQL `xp_dirtree`, Oracle UTL_HTTP, MySQL LOAD_FILE) |
| **CSRF / subdomain takeover confirmation** | Need proof that a victim context loaded a resource from your origin |

**Use `purpose`** to classify: `ssrf`, `xss`, `xxe`, `canary`, `email`, `general`.

## Procedure

1. **Provision** — call `bb_create_webhook` with:
   - `label`: what parameter/feature you are testing (e.g. `"avatar-import-url ssrf probe"`)
   - `purpose`: closest class from the table above
   - `program_id`: active program
   - `finding_id`: link to an existing finding when this is a confirmation test
   - `created_by`: your agent identity

2. **Generate payloads** — call `bb_generate_oob_payloads` with a unique, opaque `identifier` per tested input (e.g. `"avatar-url-param-attempt-1"`). Keep secrets and PII out of identifiers. Record which payload, parameter, and request correspond to each identifier.

3. **Send payload** — inject only into the authorized in-scope target. One identifier per parameter per attempt.

4. **Refresh** — call `bb_refresh_webhook` after the expected async delay. Use a bounded retry window (3–5 polls, spaced by the target's processing time); do not poll indefinitely. The UI Refresh button also works.

5. **Inspect callbacks** — call `bb_list_webhook_callbacks` then `bb_get_webhook_callback` for matches. A matching `identifier` in the URL path/query is attribution evidence; timing alone is weak.

6. **Classify the finding**:
   - Callback received → proves the server made an outbound request to your endpoint
   - Does NOT by itself prove: response access, internal-network reach, data exfiltration, or reportability
   - Raw signal with no further impact → log as an **observation**
   - Testable escalation path (SSRF → internal metadata, XSS → admin action) → create a **hypothesis** and test the chain
   - Full reproducible attack path with impact → create a **finding**

7. **Preserve evidence** — save useful callbacks as artifacts via `bb_record_test_run` or the UI "Save artifact" button before deleting. Link retained evidence to the finding.

## Labeling rules

Good labels answer: *what parameter, on what feature, testing what class*:
- `"profile-picture-url ssrf"` ✓
- `"xml-import xxe entity probe"` ✓
- `"contact-email blind-xss stored"` ✓
- `"webhook2"` ✗ — not useful

## One webhook per bounded hypothesis

Do not reuse an endpoint across unrelated programs or hypotheses. If an endpoint expires, create a fresh one and repeat only the affected test; preserve prior evidence with distinct identifiers so attempts remain distinguishable.

## Protocol support

webhook.site captures HTTP/S and DNS. For SMTP canaries (email injection), use the `email` field from `bb_create_webhook`. For DNS only, any subdomain of the `dns` field triggers a hit.
