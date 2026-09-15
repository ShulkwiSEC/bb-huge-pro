# Zimbra Dead Ends

Don't waste time on these against Zimbra 8.8.15_GA_4717.

## CVEs That Don't Apply

- **CVE-2024-45519** (postjournal RCE): Port 10031 not exposed. Service not running. CVSS 9.8 but irrelevant if the service isn't there.
- **CVE-2025-66376**: Only affects Zimbra 10.x. Our target runs 8.8.15.
- **CVE-2024-33535** (packages LFI): Admin console closed during testing before confirmation. Unconfirmed but likely mitigated if admin console is behind reverse proxy.

## Vectors That Return 403

- **REST LFI** (`/home/user/~/?autodrag=`): Mitigated. Returns 403. Don't retest.
- **JSP shell drop**: Shells removed from instance. The vector is dead.
- **Admin SOAP API on port 443**: Returns "not allowed on port 8443". The admin API only runs on 7071.

## Enumeration That Doesn't Work

- **SOAP auth error differentiation**: All responses return `AUTH_FAILED` regardless of whether the username is valid or invalid. No user enumeration possible via this path.
- **Default credentials** (admin/admin, admin/zimbra, etc.): No access. Don't brute-force — it triggers defensive shutdown.

## Open Relay — False Positive

- SMTP relay test without EHLO: external `RCPT TO` returns `250 2.1.0 Ok` even when relay is denied. Always include `EHLO` in the SMTP conversation first. The real result with EHLO is `Relay access denied`.
