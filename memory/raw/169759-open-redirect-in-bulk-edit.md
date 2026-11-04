---
title: "Open redirect in bulk edit"
type: raw-vuln-report
source: hackerone
program: shopify
platform_id: "169759"
url: https://hackerone.com/reports/169759
state: closed
published: 2016-12-04
submitted: 2016-09-16
fetched_at: 2026-11-04
immutable: true
---

# Open redirect in bulk edit

## Report Details
- **Report ID**: 169759
- **URL**: https://hackerone.com/reports/169759
- **State**: Closed
- **Severity**: N/A
- **Submitted**: 2016-09-16T05:46:18.316Z
- **Disclosed**: 2016-12-04T12:54:10.843Z

## Reporter
- **Username**: zombiehelp54
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: shopify

## Vulnerability Information
Hi , 
I have found an open redirection issue when bulk editing resources.
#PoC:
Go to `https://<shop>.myshopify.com/admin/bulk?resource_name=Product&return_to=/..//evil.com` then click the **Close** button and you'll go to *evil.com* 

Thanks!

## Attachments
No attachments
