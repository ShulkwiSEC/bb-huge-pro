---
title: "Reflected Xss on"
type: raw-vuln-report
source: hackerone
program: pushwoosh
platform_id: "182033"
url: https://hackerone.com/reports/182033
severity: low
state: closed
published: 2016-12-14
submitted: 2016-11-14
fetched_at: 2026-11-04
immutable: true
---

# Reflected Xss on 

## Report Details
- **Report ID**: 182033
- **URL**: https://hackerone.com/reports/182033
- **State**: Closed
- **Severity**: low
- **Submitted**: 2016-11-14T09:25:03.554Z
- **Disclosed**: 2016-12-14T11:50:23.292Z

## Reporter
- **Username**: d1pakda5
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: pushwoosh

## Vulnerability Information
Hi 
here is a reflected xss on your main domain

poc : ```http://www.pushwoosh.com/.xml/></noscript><script>alert(1)</script>``` 

## Attachments
No attachments
