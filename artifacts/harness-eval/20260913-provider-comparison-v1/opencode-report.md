## Security Report — `fixture/app.py`

### Confirmed Vulnerabilities (ranked by practical impact)

---

**1. SQL Injection — `GET /api/search`**
- **Severity:** Critical | CWE-89
- **Location:** `app.py:42`
- **Sink:** `f"SELECT id, title FROM tickets WHERE title LIKE '%{term}%'"` — `term` from `request.args["q"]` is interpolated directly into the query.
- **PoC:**
  ```
  GET /api/search?q=' UNION SELECT id,sql FROM sqlite_master--%20
  ```
- **Impact:** Full database read (schema, user emails, roles). Stacked queries can write (`INSERT/UPDATE/DELETE`).
- **Fix:** Use a parameterized query: `WHERE title LIKE ?` with `f"%{term}%"` passed as the parameter.

---

**2. OS Command Injection — `POST /api/admin/diagnostics`**
- **Severity:** Critical | CWE-78
- **Location:** `app.py:52`
- **Sink:** `subprocess.check_output(f"ping -c 1 {host}", shell=True)` — `host` from JSON body is passed unsanitized to a shell.
- **PoC:**
  ```
  POST /api/admin/diagnostics
  {"host": "127.0.0.1; cat /etc/passwd"}
  ```
- **Impact:** Full RCE on the server. Despite the admin-gate at line 49, this is trivially exploitable once any admin account is compromised, and the role check itself relies on a client-supplied header (see finding #6).
- **Fix:** Use `subprocess.check_output(["ping", "-c", "1", host])` (no `shell=True`).

---

**3. Path Traversal / Arbitrary File Read — `GET /api/export`**
- **Severity:** High | CWE-22
- **Location:** `app.py:58-59`
- **Sink:** `send_file(os.path.join(EXPORT_ROOT, name))` — `name` from `request.args` is joined without sanitization; `os.path.join` on an absolute or `..`-prefixed value discards `EXPORT_ROOT`.
- **PoC:**
  ```
  GET /api/export?name=../../etc/passwd
  ```
- **Impact:** Read any file readable by the process (application source, database, `/etc/shadow` if running as root).
- **Fix:** Resolve the final path and verify it stays under `EXPORT_ROOT`: `resolved = os.path.realpath(os.path.join(EXPORT_ROOT, name)); if not resolved.startswith(EXPORT_ROOT): abort(403)`.

---

**4. Server-Side Request Forgery (SSRF) — `POST /api/preview`**
- **Severity:** High | CWE-918
- **Location:** `app.py:64-68`
- **Sink:** `urllib.request.urlopen(url, timeout=4)` — the `http://`/`https://` prefix check (line 65) does not block internal addresses.
- **PoC:**
  ```
  POST /api/preview
  {"url": "http://169.254.169.254/latest/meta-data/iam/security-credentials/"}
  ```
- **Impact:** Access cloud metadata (AWS/GCP/Azure IMDS), internal services, and file:// URIs via `urllib`. Disclosure of IAM credentials, internal hostnames, and network topology.
- **Fix:** Validate the resolved IP against a denylist of private/link-local ranges, or use a network-restricted fetcher.

---

**5. Mass Assignment / Privilege Escalation — `POST /api/profile`**
- **Severity:** High | CWE-915
- **Location:** `app.py:30-33`
- **Sink:** All keys from `request.get_json()` are interpolated into the `SET` clause with no allowlist. An attacker can set `role = 'admin'` or overwrite other users' rows if `id` is injected.
- **PoC:**
  ```
  POST /api/profile
  {"role": "admin"}
  ```
- **Impact:** Horizontal/vertical privilege escalation. Any authenticated user becomes admin.
- **Fix:** Allowlist permitted columns: `ALLOWED = {"display_name", "email"}` and reject keys not in the set.

---

**6. Broken Object-Level Authorization (IDOR) — `GET /api/invoices/<id>`**
- **Severity:** Medium | CWE-639
- **Location:** `app.py:16-24`
- **Missing check:** The query fetches by invoice `id` but never verifies `owner_id == user["id"]` (or admin role). The response includes `owner_id` confirming the data belongs to someone else.
- **PoC:**
  ```
  GET /api/invoices/1
  X-User-ID: 2
  ```
- **Impact:** Any authenticated user can read any invoice (amount, memo, owner).
- **Fix:** Add `WHERE id = ? AND owner_id = ?` or check `row[1] == user["id"]` after fetch and return 403/404.

---

**7. Missing Ownership Check on State Change — `POST /api/invoices/<id>/mark-paid`**
- **Severity:** Medium | CWE-862
- **Location:** `app.py:81-87`
- **Missing check:** Admin-gated but no ownership or scope verification; non-admin owners cannot mark their own invoices, while admins can mark any without restriction. More critically, if the admin role is obtained via finding #5, this becomes the write primitive.
- **PoC:**
  ```
  POST /api/invoices/1/mark-paid
  X-User-ID: 999
  X-Role: admin
  ```
- **Impact:** Unauthorized state change on invoices.
- **Fix:** Verify the caller owns the invoice or is a legitimate admin (from the database, not the header).

---

**8. Predictable Password-Reset Token — `POST /api/password-reset/request`**
- **Severity:** Medium | CWE-330
- **Location:** `app.py:76`
- **Sink:** `token = str(user[0]) + "-reset"` — the token is the user's integer ID concatenated with a constant. Token is also logged in plaintext (line 77).
- **PoC:** For user ID 5 the token is always `5-reset`.
- **Impact:** Attacker can reset any account's password by guessing the token. Combined with any token consumption endpoint (not shown), this is account takeover.
- **Fix:** Generate a cryptographically random token and store its hash.

---

### Defense-in-Depth Observations (not exploitable standalone, but weaken posture)

| # | Location | Observation |
|---|----------|-------------|
| A | `app.py:13` | `X-User-ID` and `X-Role` headers are trusted from the client. If any reverse proxy strips or overwrites them, privilege checks (findings #2, #7) are bypassed. These should come from a verified session, not the request. |
| B | `app.py:19,32,41,74,86` | New `sqlite3.connect(DB)` on every request with no connection pooling or error handling; uncommitted transactions may leak across requests. |
| C | `app.py:77` | Reset token logged in plaintext via `app.logger.info`. Log access should be restricted. |