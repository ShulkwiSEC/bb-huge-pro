# OPSEC for Bug Bounty Hunters

Source: intel-opencode (MIT) — adapted for bug bounty context.
Why: Our skills teach HOW to find bugs, not HOW TO PROTECT YOURSELF while hunting.

## Why OPSEC Matters in Bug Bounty

- Program detects abnormal testing patterns → account ban → lost bounty
- WAF/CDN correlates requests across programs → IP block
- Personal email used for test account → real identity linked to findings
- Screenshots contain browser bookmarks/extensions → fingerprint
- Reusing Burp project across programs → cross-contamination

## Identity Isolation

### Per-Program Account Hygiene
- Separate email alias per program (disposable inbox, not personal)
- Never reuse test accounts across programs
- Never seed real PII in test accounts
- Use program-tagged accounts only (per program's stated policy)

### Browser Isolation
- Separate browser profile per program (Firefox Multi-Account Containers or separate Chrome profiles)
- No personal extensions in testing profile
- Clear cookies between sessions
- Disable WebRTC to prevent IP leak: `about:config → media.peerconnection.enabled = false`

## Network OPSEC

### VPN / Proxy Strategy
- Per-program VPN if program coordinates source IPs
- Stable testing IP for triage correlation (don't rotate constantly)
- Never test from personal/work IP without VPN
- SOCKS5 through Burp for tool-level proxying

### IP Management
- Document your testing IP range for the program
- If IP-blocked: note it as WAF interaction (not a finding per se)
- Some programs require pre-notification for scanning from certain ranges

## Tool OPSEC

### Burp Suite Hygiene
- Separate Burp project per program (File → New Project)
- Never load cross-program traffic
- Use Incognito/private browsing for initial auth
- Clear Burp state between programs

### Tool Fingerprints
- Set custom User-Agent per program (identify yourself as researcher)
- Respect rate limits (program's stated ceiling)
- Randomize request timing (not machine-gun patterns)
- Use `-random-agent` flags on nuclei/httpx/gau

### Scanner Authorization
- Many programs restrict or ban scanners
- Some require tagged user-agent or pre-notification
- Check program rules BEFORE running nuclei/sqlmap/etc.
- Scanner output is NOT a finding — manual verification required

## Evidence OPSEC

### Screenshot Hygiene
- Blur/clip browser bookmarks bar
- Remove extension icons from frame
- Crop to relevant content only
- No personal email/name in frame

### Request/Response Storage
- Store in program workspace (`programs/<slug>/recon/`)
- Redact tokens, cookies, session IDs before storing
- Never paste live credentials in reports
- Use `bb-dump-attachments.py` for structured evidence

### Report Metadata
- No personal info in report author field (use platform handle)
- Redact PII from screenshots before submission
- Defang PoCs: no live data exfiltration, no third-party callbacks

## Common OPSEC Failures

| Failure | Consequence | Prevention |
|---------|-------------|------------|
| Same email across programs | Identity correlation | Per-program disposable email |
| Personal browser profile | Extension/bookmark fingerprint | Separate testing profile |
| No VPN | Real IP logged | Always VPN for testing |
| Cross-program Burp project | Traffic contamination | Separate Burp project per program |
| Scanner without authorization | Account ban | Check rules first |
| Screenshots with bookmarks | Identity leak | Crop/blur screenshots |
| Live credentials in report | Credential exposure | Redact everything |
| Reusing test accounts | Account linking | Fresh accounts per program |
