# Vulnerability Case Template

Source: aleff-github/vuln-report-kit (MIT) — adapted for bb-huge workspace.
Why: Standardizes how we document each finding from discovery to submission.
Use this structure in `programs/<slug>/findings/<id>/` alongside portal records.

## Case Folder Structure

```
programs/<slug>/findings/<id>/
├── 00-overview.md          # Title, severity, status, links
├── 01-target.md            # Asset, endpoint, scope confirmation
├── 02-reproduction.md      # Steps to reproduce, requests/responses
├── 03-impact.md            # Business impact, affected users, data types
├── 04-evidence.md          # Screenshots, HARs, tool output
├── 05-remediation.md       # Root cause, fix recommendation
├── 06-timeline.md          # Discovery → triage → submission dates
├── poc_<id>_<slug>.py      # Executable PoC script
├── 99-final-report.md      # Platform-ready submission draft
└── attachments/            # Screenshots, HARs, raw evidence
```

## 00-overview.md

```markdown
# [Finding Title]

- **Status:** [discovered | debugging | confirmed | reported | rewarded | denied]
- **Severity:** [Critical | High | Medium | Low | Informational]
- **CVSS 3.1:** [score] — [vector string]
- **CWE:** [CWE-XXX]
- **Platform:** [HackerOne | Bugcrowd | Intigriti | bugbounty.sa | ...]
- **Program:** [program name]
- **Asset:** [domain/URL]
- **Endpoint:** [method + path]
- **Parameter:** [param name if applicable]
- **Discovered:** [date]
- **Submitted:** [date]
- **Report URL:** [platform link]
```

## 01-target.md

```markdown
# Target Information

## Asset
- **URL:** [exact URL]
- **Scope:** [in-scope | out-of-scope — confirm with scope.yaml]
- **Scope clause:** [exact policy line that covers this asset]

## Authentication
- **Required:** [yes/no]
- **Account used:** [attacker account label]
- **Victim account:** [victim account label if IDOR/BOLA]

## Technology Stack
- **Server:** [nginx/Apache/IIS/etc.]
- **Framework:** [Laravel/Django/Spring/etc.]
- **Database:** [PostgreSQL/MySQL/MongoDB/etc.]
- **WAF/CDN:** [Cloudflare/Akamai/AWS WAF/None]
```

## 02-reproduction.md

```markdown
# Steps to Reproduce

## Prerequisites
- [ ] Two accounts created (attacker + victim)
- [ ] Attacker logged in, token captured
- [ ] Victim account has test data

## Step 1: [Action]
[Description of what to do]

**Request:**
```http
POST /api/vulnerable HTTP/1.1
Host: target.com
Authorization: Bearer ATTACKER_TOKEN
Content-Type: application/json

{"param": "value"}
```

**Response:**
```json
{"status": "ok", "data": "victim's private data"}
```

## Step 2: [Next action]
...

## Expected vs Actual
- **Expected:** [what should happen — 403, no data, etc.]
- **Actual:** [what actually happens — data returned, etc.]

## PoC Script
```bash
python3 poc_<id>_<slug>.py
# Requires: TARGET=https://target.com ATTACKER_TOKEN=xxx
```
```

## 03-impact.md

```markdown
# Impact Assessment

## Direct Impact
- **Data exposed:** [emails, PII, financial data, credentials, ...]
- **Users affected:** [number or "all users"]
- **Attacker capability:** [what an attacker can do]

## Business Impact
- **Confidentiality:** [High/Low/None]
- **Integrity:** [High/Low/None]
- **Availability:** [High/Low/None]

## Chain Potential
- **Can this be chained?** [yes/no]
- **If yes, what chains?** [specific chain description]
- **Standalone impact:** [can attacker use this alone?]

## CVSS Calculation
[Full CVSS 3.1 vector with justification for each metric]
```

## 04-evidence.md

```markdown
# Evidence

## Screenshots
[Annotated screenshots showing the vulnerability]

## Request/Response Captures
[Full HTTP request/response pairs]

## Tool Output
[Relevant output from nuclei, sqlmap, ffuf, etc.]

## Evidence Hygiene
- [ ] All tokens replaced with ATTACKER_TOKEN_HERE
- [ ] All emails replaced with attacker@/victim@ test emails
- [ ] All names replaced with Attacker User/Victim User
- [ ] No real PII in any evidence
- [ ] Original unredacted copies stored locally (never submitted)
```

## 05-remediation.md

```markdown
# Remediation

## Root Cause
[1-2 sentences explaining WHY the vulnerability exists]

## Fix
[Specific code change or configuration fix]

## Verification
[How to verify the fix works — re-run the PoC, it should fail]
```

## 06-timeline.md

```markdown
# Timeline

| Date | Event |
|------|-------|
| [date] | Discovered during [hunt/explored/tested] |
| [date] | Validated with [method] |
| [date] | Submitted to [platform] |
| [date] | Triaged as [severity] |
| [date] | Fixed by vendor |
| [date] | Bounty awarded |
```

## Secret Scanning Patterns

Before submitting, scan evidence for leaked secrets:
```
Private keys (BEGIN RSA/OPENSSH/EC PRIVATE KEY)
Authorization headers (Authorization: Bearer/Basic)
JWT tokens (eyJ...)
AWS keys (AKIA...)
GitHub tokens (ghp_, gho_, ghs_, ghr_)
Google API keys (AIza...)
Slack tokens (xoxb-, xoxp-)
Stripe keys (sk_live_, sk_test_)
API keys / client secrets
Cookies / session IDs
Password assignments (password=, passwd=, pwd=)
Email addresses
Private IPs (10.x, 172.16-31.x, 192.168.x)
Localhost URLs
Basic auth URLs
```

Replace with placeholders:
```
<REDACTED_TOKEN>, <REDACTED_COOKIE>, <REDACTED_JWT>,
<REDACTED_GITHUB_TOKEN>, <REDACTED_AWS_ACCESS_KEY>,
<EMAIL>, <PRIVATE_IP>, <LOCAL_URL>
```
