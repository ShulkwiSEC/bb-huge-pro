---
title: "Self XSS"
type: raw-vuln-report
source: hackerone
program: shopify
platform_id: "982510"
url: https://hackerone.com/reports/982510
state: closed
published: 2020-09-17
submitted: 2020-09-15
fetched_at: 2026-11-04
immutable: true
---

# Self XSS

## Report Details
- **Report ID**: 982510
- **URL**: https://hackerone.com/reports/982510
- **State**: Closed
- **Severity**: N/A
- **Submitted**: 2020-09-15T09:58:16.788Z
- **Disclosed**: 2020-09-17T16:07:54.581Z

## Reporter
- **Username**: ahmedalahmed
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: shopify

## Vulnerability Information
I have found self xss in `myshopify.com/admin/apps/import-store/`
POC

1 - Go to yourstore.myshopify.com
2 - Go to settings > App -> Import [ maybe ask you for your platform select any one ]
3 -  Upload  file csv with file name payload xss "><img src=xx onerror=alert(document.domain)>

## Impact

XSS Attack

## Attachments
- xss.png
