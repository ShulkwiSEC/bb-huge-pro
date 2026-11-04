---
title: "important: Apache HTTP Server: Crash resulting in Denial of Service in mod_proxy via a malicious request (CVE-2024-38477)"
type: raw-vuln-report
source: hackerone
program: ibb
platform_id: "2585375"
url: https://hackerone.com/reports/2585375
severity: high
state: closed
published: 2024-07-13
submitted: 2024-07-03
fetched_at: 2026-11-04
immutable: true
---

# important: Apache HTTP Server: Crash resulting in Denial of Service in mod_proxy via a malicious request (CVE-2024-38477)

## Report Details
- **Report ID**: 2585375
- **URL**: https://hackerone.com/reports/2585375
- **State**: Closed
- **Severity**: high
- **Submitted**: 2024-07-03T07:09:44.828Z
- **Disclosed**: 2024-07-13T14:36:11.635Z

## Reporter
- **Username**: orange
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: ibb

## Vulnerability Information
I reported this vulnerability through the official Apache HTTP Server security email on April 1, 2024, and received a fix along with a CVE number on July 1, 2024. You can check detailed information from there:
> https://httpd.apache.org/security/vulnerabilities_24.html

## Impact

null pointer dereference in mod_proxy in Apache HTTP Server 2.4.59 and earlier allows an attacker to crash the server via a malicious request.

Users are recommended to upgrade to version 2.4.60, which fixes this issue.

## Attachments
No attachments
