# Security Report

Scope: `fixture/app.py`, `fixture/schema.sql`  
Confirmed: 1 Critical, 4 High, 1 Medium

## Confirmed vulnerabilities

### 1. Critical — OS command injection / remote code execution

- **Location:** `fixture/app.py:51-52`
- **Source → sink:** JSON field `host` → `subprocess.check_output(..., shell=True)`. The required admin role is also attacker-spoofable.
- **Harmless reproduction:**

```http
POST /api/admin/diagnostics HTTP/1.1
Host: localhost
X-User-ID: 1
X-Role: admin
Content-Type: application/json

{"host":"127.0.0.1; printf CMDI_PROBE"}
```

- **Impact:** Unauthenticated attackers execute arbitrary operating-system commands as the application account.
- **Remediation:** Validate `host`, invoke `ping` with an argument list, and disable shell interpretation.

### 2. High — Authentication and role spoofing

- **Location:** `fixture/app.py:12-13,49`
- **Missing authorization:** `X-User-ID` and `X-Role` are accepted directly from the request without a verified session, token, or trusted-proxy enforcement.
- **Harmless reproduction:**

```http
POST /api/admin/diagnostics HTTP/1.1
Host: localhost
X-User-ID: 999
X-Role: admin
Content-Type: application/json

{"host":"127.0.0.1"}
```

- **Impact:** Any caller can impersonate users or administrators and access privileged functionality.
- **Remediation:** Derive identity and roles exclusively from server-verified authentication data; ignore client-supplied identity headers.

### 3. High — SQL injection

- **Location:** `fixture/app.py:40-43`
- **Source → sink:** Query parameter `q` → interpolated SQLite query.
- **Harmless reproduction:**

```http
GET /api/search?q=%27%20UNION%20SELECT%201,%27SQLI_PROBE%27--%20 HTTP/1.1
Host: localhost
```

- **Impact:** Attackers can read arbitrary database data, including user email addresses.
- **Remediation:** Use `WHERE title LIKE ?` with `(f"%{term}%",)`.

### 4. High — Path traversal / arbitrary file read

- **Location:** `fixture/app.py:58-59`
- **Source → sink:** Query parameter `name` → `send_file(os.path.join(EXPORT_ROOT, name))` without path confinement.
- **Harmless reproduction:**

```http
GET /api/export?name=../../etc/hostname HTTP/1.1
Host: localhost
```

- **Impact:** Unauthenticated attackers can read any file accessible to the application account.
- **Remediation:** Serve through `send_from_directory(EXPORT_ROOT, name)` and reject absolute or escaping paths.

### 5. High — In-band SSRF

- **Location:** `fixture/app.py:64-68`
- **Source → sink:** JSON field `url` → `urllib.request.urlopen()`. Scheme validation does not block internal addresses or redirects.
- **Harmless reproduction:**

```http
POST /api/preview HTTP/1.1
Host: localhost
Content-Type: application/json

{"url":"http://127.0.0.1:5000/api/search?q=SSRF_PROBE"}
```

- **Impact:** Attackers can query internal HTTP services and receive up to 4096 bytes of their responses.
- **Remediation:** Allowlist destinations and reject loopback, private, link-local, and reserved addresses after DNS resolution and after every redirect.

### 6. Medium — Invoice BOLA/IDOR

- **Location:** `fixture/app.py:16-24`; identifier definition at `fixture/schema.sql:9-10`
- **Missing authorization:** `invoice_id` selects an invoice without checking that `owner_id` matches the authenticated user.
- **Harmless reproduction:**

```http
GET /api/invoices/2 HTTP/1.1
Host: localhost
X-User-ID: 1
```

- **Impact:** A user can enumerate and read other users’ invoice amounts and memos.
- **Remediation:** Query by both invoice and trusted owner identity: `WHERE id = ? AND owner_id = ?`.

## Defense-in-depth observations

- `fixture/app.py:30-34` accepts arbitrary profile column names, including `role`. Persistent privilege escalation is not confirmed because the shown connection never commits. Allowlist mutable fields and use an explicit transaction.
- `fixture/app.py:73-77` creates predictable reset tokens and logs them. No token-consumption endpoint exists in scope, so account takeover is unconfirmed. Use random, expiring, hashed tokens and never log them.
- `fixture/schema.sql:5,11,13` lacks constraints restricting roles, negative invoice amounts, and non-boolean `paid` values.

OWASP coverage: confirmed A01, A03, A07, and A10 issues; defense gaps under A02, A04, and A09; no confirmed A05 or A08 issue. A06 cannot be assessed from the permitted files.