---
title: "DOMXSS in redirect param"
type: raw-vuln-report
source: hackerone
program: semmle
platform_id: "361287"
url: https://hackerone.com/reports/361287
severity: high
state: closed
published: 2019-03-20
submitted: 2018-06-03
fetched_at: 2026-11-04
immutable: true
---

# DOMXSS in redirect param

## Report Details
- **Report ID**: 361287
- **URL**: https://hackerone.com/reports/361287
- **State**: Closed
- **Severity**: high
- **Submitted**: 2018-06-03T10:03:13.734Z
- **Disclosed**: 2019-03-20T12:34:50.453Z

## Reporter
- **Username**: flamezzz
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: semmle

## Vulnerability Information
#Summary
The **redirect** param can consist of a ``javascript:`` url, which results in XSS. If a victim visits a malicious URL and logs in, the attacker can perform actions on behalf of the victim.

#Steps to reproduce
1) Logout
2) Visit `` https://lgtm-com.pentesting.semmle.net/?redirect=javascript:prompt(document.domain)%2f%2f
 ``
3) Log in through email

## Impact

If a victim visits a malicious URL and logs in, the attacker can perform actions on behalf of the victim.

## Attachments
No attachments
