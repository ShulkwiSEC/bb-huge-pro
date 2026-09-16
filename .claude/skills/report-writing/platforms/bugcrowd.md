# Bugcrowd Report Template

## Structure

```markdown
# [IDOR] User order history accessible without authorization via /api/users/{id}/orders

**VRT Category:** Broken Access Control > IDOR > P2

## Severity Request

**Severity:** P2 (High)
**CVSS 3.1:** 7.5 (AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N)

I request P2 severity because:
- Direct read access to other users' PII (email, address, payment data)
- Affects all user accounts on the platform
- No user interaction required — exploitable by any authenticated user
- Automated enumeration could exfiltrate all [N] user records in minutes
- This maps to VRT "Broken Access Control > IDOR" which is P2

## Description

[Impact-first paragraph. Start with what an attacker can do.]

## Steps to Reproduce

[Exact HTTP requests, exact responses — copy-paste ready]

## Proof of Concept

[Screenshot/video showing the actual impact]

## Expected vs Actual Behavior

**Expected:** 403 Forbidden when user_id does not match authenticated user
**Actual:** 200 OK with victim's full order data

## Remediation

Add ownership verification: `if order.user_id != current_user.id: raise 403`
```

## Bugcrowd-Specific Notes

- **Tone:** Structured. The severity-request paragraph is critical — Bugcrowd respects it.
- **VRT mapping:** Always include the VRT category. Triagers use it to classify.
- **Severity:** You propose via severity-request paragraph; triager confirms or overrides.
- **Attachments:** PNG, JPEG, GIF, MP4, PDF. Max 20 files, 400 MB each.
- **OOS clauses:** If a program's OOS seems to conflict with your finding, address it in the severity-request with evidence.
- **Severity-request formula:** Anchor in CVSS vector string + business impact. "CVSS 3.1 AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N = 7.5 High because Confidentiality:High applies to cross-tenant data exposure."
