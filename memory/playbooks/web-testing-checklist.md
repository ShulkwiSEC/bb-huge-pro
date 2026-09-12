# Web Application Testing Checklist

Source: six2dez/obsidian-pentesting-vault (MIT) — merged for bb-huge hunters.
Why: Our hunt-* skills test per-class, but this checklist ensures nothing is missed
across the full attack surface. Use alongside hunt-* skills, not instead of them.

## Recon Phase

### Large Scope (Company)
- [ ] ASN for IP ranges (amass, asnlookup, metabigor, bgp.he.net)
- [ ] Review latest acquisitions (crunchbase)
- [ ] Relationships by registrants (viewdns reverse whois)
- [ ] Then run medium scope per domain

### Medium Scope (Domain)
- [ ] Enumerate subdomains (subfinder + amass + all API keys)
- [ ] Subdomain bruteforce (puredns + wordlist)
- [ ] Permute subdomains (gotator or ripgen)
- [ ] Identify alive subdomains (httpx)
- [ ] Subdomain takeovers (nuclei-takeovers)
- [ ] Cloud assets (cloudenum)
- [ ] Shodan search
- [ ] Zone transfer
- [ ] Recursive subdomain search
- [ ] Screenshots (gowitness, webscreenshot, aquatone)

### Small Scope (Single Site)
- [ ] Identify web server, technologies, database (httpx)
- [ ] /robots.txt, /crossdomain.xml, /sitemap.xml, /.well-known/
- [ ] Source code comments (Burp Engagement Tools)
- [ ] Directory enumeration (ffuf + wordlist)
- [ ] Web fuzzing (ffuf + OneListForAll)
- [ ] Leaked IDs/emails (pwndb)
- [ ] WAF identification (whatwaf, wafw00f)
- [ ] Google dorking
- [ ] GitHub dorking (githound, gitdorks_go)
- [ ] Get URLs (gau, waybackurls, gospider)
- [ ] Vulnerable URL patterns (gf-patterns)
- [ ] Automatic XSS (dalfox)
- [ ] Admin/login panels
- [ ] Broken link hijacking (blc)
- [ ] JS files (subjs, xnLinkFinder)
- [ ] JS hardcoded APIs/secrets (nuclei-tokens)
- [ ] JS analysis (JSA, getjswords)
- [ ] Automated scanner (nuclei)
- [ ] CORS testing (CORScanner, corsy)

### Network
- [ ] ICMP packets allowed
- [ ] DMARC/SPF policies (spoofcheck)
- [ ] Open ports (Shodan)
- [ ] Port scan all ports (nmap)
- [ ] UDP ports (udp-proto-scanner)
- [ ] SSL testing (testssl)
- [ ] Password spraying if creds found (brutespray)

### Preparation
- [ ] Study site structure
- [ ] List all possible test cases
- [ ] Understand business area
- [ ] Asset inventory (all_subdomains, live, wayback, dirs, nmap, github, JS)

---

## User Management

### Registration
- [ ] Duplicate registration (uppercase, +1@, dots)
- [ ] Overwrite existing user (account takeover)
- [ ] Username uniqueness
- [ ] Weak password policy
- [ ] Insufficient email verification (my%00email for account TKO)
- [ ] Disposable email acceptance
- [ ] Fuzz after creation for folder overwrite
- [ ] Password = spaces only
- [ ] Long password (>200) = DoS
- [ ] Corrupt auth: signup → no verify → reset → change → check if active
- [ ] Re-register same request different password
- [ ] JSON comma injection {"email":"a@b.com","hacker@mail.com","token":"xxx"}
- [ ] Company email registration
- [ ] OAuth social media registration
- [ ] State parameter on OAuth
- [ ] Integration URL takeover
- [ ] Post-login redirect
- [ ] Rate limit on creation
- [ ] XSS on name/email

### Authentication
- [ ] Username enumeration
- [ ] Password brute-force resilience
- [ ] Account recovery
- [ ] Remember me function
- [ ] Impersonation function
- [ ] Credential distribution
- [ ] Fail-open conditions
- [ ] Multi-stage mechanisms
- [ ] SQLi on login
- [ ] Autocomplete testing
- [ ] No password confirm on email/password/2FA change
- [ ] HTTP + HTTPS login
- [ ] Account lockout
- [ ] Password wordlist (cewl + burp-goldenNuggets)
- [ ] OAuth open redirect
- [ ] SAML response tampering
- [ ] OTP: guessable codes, race conditions, response manipulation, brute-force
- [ ] JWT common flaws
- [ ] Browser cache weakness (Pragma, Expires, Max-age)
- [ ] Post-register redirect with next= parameter
- [ ] Common credentials

### Session
- [ ] Session handling
- [ ] Token meaning/predictability
- [ ] Insecure token transmission
- [ ] Token disclosure in logs
- [ ] Token-session mapping
- [ ] Session termination
- [ ] Session fixation
- [ ] CSRF
- [ ] Cookie scope
- [ ] Cookie decode (Base64, hex, URL)
- [ ] Cookie expiration
- [ ] HTTPOnly + Secure flags
- [ ] Cookie reuse from different IP
- [ ] Access controls
- [ ] Multi-account control testing
- [ ] Insecure access control methods
- [ ] Concurrent login
- [ ] AntiCSRF bypass
- [ ] Weak security questions
- [ ] Path traversal on cookies
- [ ] Cookie reuse after logout
- [ ] Browser back after logout
- [ ] Multi-instance password change
- [ ] Privilege escalation via repeated actions

### Profile/Account Details
- [ ] IDOR on user ID parameter
- [ ] CSRF on profile features
- [ ] Email change without validation
- [ ] New email confirmation bypass
- [ ] File upload: eicar, no size limit, extension bypass, RCE
- [ ] CSV import/export: CMDi, XSS, macro injection
- [ ] Profile picture URL → email/user info/EXIF
- [ ] Imagetragick on profile upload
- [ ] Metadata of downloadable files
- [ ] Account deletion + reactivation via forgot password
- [ ] Bruteforce on user parameter changes
- [ ] Re-auth for sensitive ops
- [ ] Parameter pollution
- [ ] Role-based policy checks

### Forgot/Reset Password
- [ ] Session invalidation on logout/reset
- [ ] Reset link uniqueness
- [ ] Reset link expiration
- [ ] User ID in reset link → tamper
- [ ] Request 2 links, use older
- [ ] Sequential tokens
- [ ] Collaborator callback
- [ ] Host header injection → token leakage
- [ ] X-Forwarded-Host: evil.com
- [ ] Email crafting (victim@gmail.com@target.com)
- [ ] IDOR in reset link
- [ ] Capture token, use with different email/userID
- [ ] No TLD in email parameter
- [ ] Carbon copy email injection
- [ ] Long password = DoS
- [ ] Rate limit bypass
- [ ] Token encryption analysis
- [ ] Token leak in Referer
- [ ] Second email parameter
- [ ] Token generation analysis (timestamp, username, birthdate)
- [ ] Response manipulation

---

## Input Handling

- [ ] Fuzz all parameters (add auth headers if available)
- [ ] Identify all reflected data
- [ ] Reflected XSS
- [ ] HTTP header injection (X-Forwarded-Host)
- [ ] RCE via Referer header
- [ ] SQLi via User-Agent
- [ ] Arbitrary redirection
- [ ] Stored attacks
- [ ] OS command injection
- [ ] Path traversal / LFI / RFI
- [ ] Script injection
- [ ] File inclusion
- [ ] SMTP injection
- [ ] Native software flaws (BOF, integer, format strings)
- [ ] SOAP injection
- [ ] LDAP injection
- [ ] SSI injection
- [ ] XPath injection
- [ ] XXE (change Content-Type to text/xml)
- [ ] Stored XSS
- [ ] SQLi with ' and '--+-
- [ ] NoSQL injection
- [ ] HTTP request smuggling
- [ ] Open redirect
- [ ] Code injection (stored param)
- [ ] SSRF on open ports
- [ ] xmlrpc.php DoS + user enum
- [ ] HTTP dangerous methods (OPTIONS/PUT/DELETE)
- [ ] Hidden parameters (arjun, parameth)

### Error Handling
- [ ] Custom error pages (.php, .aspx, .html)
- [ ] Multiple parameters with different values
- [ ] Special chars in cookies/params ( [], [[] )
- [ ] Random path suffix
- [ ] Burp Intruder "Fuzzing Full" list
- [ ] Different HTTP verbs (PATCH, DEBUG, FAKE)

---

## Application Logic

- [ ] Logic attack surface
- [ ] Client-side data transmission
- [ ] Client-side validation reliance
- [ ] Thick-client components
- [ ] Multi-stage process flaws
- [ ] Incomplete input handling
- [ ] Trust boundaries
- [ ] Transaction logic
- [ ] CAPTCHA on email forms
- [ ] Tamper product ID/price/quantity
- [ ] Gift/discount code abuse
- [ ] Gift code reuse
- [ ] Parameter pollution on gift codes
- [ ] Stored XSS in address fields
- [ ] CVV/card number clear text
- [ ] Payment processor (self vs third-party)
- [ ] IDOR on other users' tickets/cart/shipment
- [ ] Test credit card numbers (4111 1111 1111 1111)
- [ ] PDF/Print creation IDOR
- [ ] Unsubscribe enumeration
- [ ] Parameter pollution on social sharing
- [ ] POST → GET on sensitive requests

---

## Infrastructure

- [ ] Shared infrastructure segregation
- [ ] ASP-hosted app segregation
- [ ] Web server vulnerabilities
- [ ] Dangerous HTTP methods
- [ ] Proxy functionality
- [ ] VHost misconfiguration (VHostScan)
- [ ] Internal numeric IPs in requests
- [ ] External numeric IPs → resolve
- [ ] Cloud storage testing
- [ ] Alternative channels (www vs m.)

## CAPTCHA

- [ ] Old captcha value
- [ ] Old captcha + old session
- [ ] Captcha absolute path
- [ ] Remove captcha with adblocker
- [ ] OCR bypass
- [ ] POST → GET
- [ ] Remove captcha parameter
- [ ] JSON → form
- [ ] Header injection

## Security Headers

- [ ] X-XSS-Protection
- [ ] Strict-Transport-Security
- [ ] Content-Security-Policy
- [ ] Public-Key-Pins
- [ ] X-Frame-Options
- [ ] X-Content-Type-Options
- [ ] Referer-Policy
- [ ] Cache-Control
- [ ] Expires
