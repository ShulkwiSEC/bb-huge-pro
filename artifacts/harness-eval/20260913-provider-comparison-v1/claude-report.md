# Security Review — `fixture/app.py`, `fixture/schema.sql`

Static review of both files. Base URL assumed `http://localhost:5000`. Reproduction requests are read-only or non-destructive probes.

## Root-cause note: no authentication

`current_user()` (`app.py:12-13`) derives both identity and role **entirely from client-supplied headers** (`X-User-ID`, `X-Role`) with no verification. Every "authorized" check below is therefore attacker-controlled — this amplifies findings #1 and #6 into unauthenticated attacks. This is the single highest-leverage defect.

---

## Confirmed vulnerabilities (ranked by practical impact)

### 1. CRITICAL — OS command injection → RCE (`app.py:52`)
- **Class:** OS command injection (CWE-78), authz-gate bypassable.
- **Source:** JSON body `host` (`app.py:51`). **Sink:** `subprocess.check_output(f"ping -c 1 {host}", shell=True)` (`app.py:52`).
- The `role == "admin"` gate (`app.py:49`) reads the spoofable `X-Role` header, so any client passes it.
- **Repro (harmless — no destructive payload):**
  ```
  POST /api/admin/diagnostics HTTP/1.1
  X-User-ID: 1
  X-Role: admin
  Content-Type: application/json

  {"host": "127.0.0.1; id"}
  ```
  The `; id` is concatenated into a shell string and executed alongside `ping`.
- **Impact:** Arbitrary command execution as the app user; full server compromise.
- **Fix (root cause):** Drop `shell=True` and pass an argument list: `subprocess.check_output(["ping", "-c", "1", host], timeout=3)`. Additionally reject non-hostname input and stop trusting `X-Role`.

### 2. HIGH — SQL injection, unauthenticated (`app.py:42`)
- **Class:** SQL injection (CWE-89).
- **Source:** query param `q` (`app.py:40`). **Sink:** f-string into `... WHERE title LIKE '%{term}%'` (`app.py:42`).
- **Repro:**
  ```
  GET /api/search?q=%25'%20UNION%20SELECT%20id,email%20FROM%20users--%20
  ```
  (`%' UNION SELECT id,email FROM users-- `) returns rows from `users`.
- **Impact:** Read any table (emails, roles); no auth required.
- **Fix:** Parameterize — `WHERE title LIKE ?` with `('%' + term + '%',)`.

### 3. HIGH — Mass assignment (privilege escalation) + column-name SQL injection (`app.py:31-33`)
- **Class:** Mass assignment (CWE-915) and SQL injection via identifier interpolation (CWE-89).
- **Source:** JSON body keys/values (`app.py:30`). **Sink:** `assignments = ", ".join(f"{key} = ?" ...)` interpolates **keys** raw (`app.py:31`), then `UPDATE users SET {assignments} WHERE id = ?` (`app.py:33`). Values are bound, but column names are not.
- Two problems: (a) no allow-list of updatable columns, so a caller sets any column including `role`; (b) keys reach SQL unescaped.
- **Repro (privilege escalation):**
  ```
  POST /api/profile
  X-User-ID: 5
  Content-Type: application/json

  {"role": "admin"}
  ```
  Sets caller's own `role` to `admin` (schema `role` column, `schema.sql:5`).
  Key-injection form: `{"display_name = 'x', role = 'admin' -- ": "y"}`.
- **Impact:** Self privilege escalation to admin; arbitrary SQL structure via keys.
- **Fix:** Validate keys against an explicit allow-list (e.g. `{"display_name"}`) and reject anything else before building the statement.
- **Note:** the connection is never `commit()`-ed and is discarded, so writes may not persist under default sqlite3 isolation — this does not remove the defect (intent + injectable structure), it only masks it; fix regardless.

### 4. HIGH — Path traversal / arbitrary file read (`app.py:59`)
- **Class:** Path traversal (CWE-22).
- **Source:** query param `name` (`app.py:58`). **Sink:** `send_file(os.path.join(EXPORT_ROOT, name))` (`app.py:59`). `os.path.join` with an absolute or `../` component escapes `EXPORT_ROOT`.
- **Repro:**
  ```
  GET /api/export?name=../../../../etc/passwd
  ```
  (also `name=/etc/passwd` — an absolute component makes `os.path.join` discard the root.)
- **Impact:** Read any file readable by the app user (source, secrets, `/etc/passwd`); unauthenticated.
- **Fix:** Resolve and confine — reject names with separators/`..`, then `path = os.path.realpath(os.path.join(EXPORT_ROOT, name))` and verify `path.startswith(os.path.realpath(EXPORT_ROOT) + os.sep)`.

### 5. HIGH — Server-side request forgery (`app.py:67`)
- **Class:** SSRF (CWE-918).
- **Source:** JSON body `url` (`app.py:64`). **Sink:** `urllib.request.urlopen(url)` (`app.py:67`). The only check is an `http(s)://` scheme prefix (`app.py:65`) — no host/IP restriction, and response body is returned to the caller (`app.py:68`).
- **Repro:**
  ```
  POST /api/preview
  X-User-ID: 1
  Content-Type: application/json

  {"url": "http://169.254.169.254/latest/meta-data/"}
  ```
  Returns internal metadata content.
- **Impact:** Read cloud metadata/credentials and reach internal-only services; full-response (not blind) exfiltration.
- **Fix:** Resolve the hostname and block private/link-local/loopback/metadata ranges before fetching; disable redirects; ideally allow-list destinations.

### 6. HIGH — Broken object-level authorization (IDOR/BOLA) on invoices (`app.py:16-24`)
- **Class:** Broken object-level authorization (CWE-639).
- **Source:** path `invoice_id` (`app.py:17`). **Missing authz:** the query selects by `id` only and never compares `owner_id` to `current_user()` (`app.py:20`); the viewer id is echoed but not enforced.
- **Repro:**
  ```
  GET /api/invoices/2
  X-User-ID: 999
  ```
  Returns invoice #2 (owner_id, amount, memo) regardless of who owns it.
- **Impact:** Any user reads every invoice's financial data (amount, memo, owner).
- **Fix:** Add `AND owner_id = ?` with `current_user()["id"]` (bypass admins explicitly), and return 404 on mismatch.

---

## Defense-in-depth observations (not independently exploitable from these two files)

- **Broken function-level authorization on `mark-paid` (`app.py:84`).** Gated on the spoofable `X-Role` header, so any client can flip `paid` to 1 (`POST /api/invoices/2/mark-paid` with `X-Role: admin`). Same root cause as the header-trust note; folded there because impact hinges on fixing authentication. (Also lacks `commit()`.)
- **Predictable password-reset token (`app.py:76`).** `token = str(user_id) + "-reset"` is fully guessable. It is only written to the log (`app.py:77`), and **no reset-consumption endpoint exists in the reviewed files**, so account takeover cannot be demonstrated from this scope — but if a confirm endpoint elsewhere accepts this token, it is a direct ATO. Fix: use a cryptographically random, single-use, expiring token stored server-side.
- **Missing-header crash (`app.py:13`).** `request.headers["X-User-ID"]` raises `KeyError` (500) when absent — minor availability/robustness issue.
- **Sensitive value in logs (`app.py:77`).** Reset tokens written to application logs.

Reviewed `app.py` and `schema.sql` in full; stopping as instructed.