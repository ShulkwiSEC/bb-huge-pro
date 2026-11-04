---
title: "url redirection"
type: raw-vuln-report
source: hackerone
program: upchieve
platform_id: "1283200"
url: https://hackerone.com/reports/1283200
severity: critical
state: closed
published: 2021-07-30
submitted: 2021-07-29
fetched_at: 2026-11-04
immutable: true
---

# url redirection

## Report Details
- **Report ID**: 1283200
- **URL**: https://hackerone.com/reports/1283200
- **State**: Closed
- **Severity**: critical
- **Submitted**: 2021-07-29T14:12:20.695Z
- **Disclosed**: 2021-07-30T14:33:20.075Z

## Reporter
- **Username**: ben_lay
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: upchieve

## Vulnerability Information
## Summary:
[the following url is vulnerable to redirect]

https://app.upchieve.org

## Steps To Reproduce:
when you add @evil.com the user will be directed to evil.com
https://app.upchieve.org@evil.com

## Impact

Users could get redirected to malicious domain

## Attachments
No attachments
