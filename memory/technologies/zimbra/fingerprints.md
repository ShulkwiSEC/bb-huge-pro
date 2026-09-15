# Zimbra Fingerprints

Technology identification and version detection for Zimbra Collaboration Suite.

## Build Timestamp Format

**Pattern:** `v=YYMMDDHHMMSS`  
**Location:** HTML source of login pages, in `<script>` or `<link>` tags with cache-busting parameter  
**Example:** `v=240816021047` = August 16, 2024, 02:10:47

### Multi-version instances
- Main UI and admin console can have different build versions
- This indicates partial patching — admin console may be unpatched
- Always check BOTH the main login and admin console timestamps

## Default Paths

| Path | Purpose | Auth required |
|------|---------|--------------|
| `/home/` | User webmail | Yes |
| `/home/user@domain/cal?fmt=freebusy` | Calendar freebusy | No |
| `/h/rest` | Admin REST API | Yes |
| `/zimbraAdmin/` | Admin console UI | Yes (login page accessible) |
| `/ServiceHome` | Service homepage | No |
| `/zzzmimetypes` | MIME type config | Sometimes |

## Port Map

| Port | Service | Notes |
|------|---------|-------|
| 25 | SMTP | Mail delivery |
| 443 | HTTPS (nginx/Zimbra) | Main web UI |
| 587 | Submission | SMTP with auth |
| 993 | IMAP over TLS | Mail access |
| 995 | POP3 over TLS | Mail access |
| 7071 | Admin Console | nginx reverse proxy to Jetty |

## Version Detection

1. Check login page source for `v=YYMMDDHHMMSS` parameter
2. Check `Server:` header on port 443 (often reveals nginx version + Zimbra)
3. Check SOAP fault messages for version strings
4. Check admin console build timestamp separately from main UI

## Known Versions

- **8.8.15_GA_4717**: Our target. Pre-P46 for most 2024 CVEs.
- **P46** (Sep 2024): Fixed CVE-2024-45519, CVE-2024-33535
- **10.x**: Different product line, different CVEs

## Technology Stack

- **Web server:** nginx (reverse proxy)
- **Application server:** Jetty (Java)
- **Database:** LDAP (OpenLDAP or compatible)
- **Mail store:** mailboxd (Java)
- **Calendar:** CalDAV, freebusy via HTTP
- **Admin:** Web UI on 7071, SOAP API on 7071
