---
title: "Text injection at https://media.hboeck.de"
type: raw-vuln-report
source: hackerone
program: hannob
platform_id: "434670"
url: https://hackerone.com/reports/434670
severity: low
state: closed
published: 2019-03-22
submitted: 2018-11-06
fetched_at: 2026-11-04
immutable: true
---

# Text injection at https://media.hboeck.de

## Report Details
- **Report ID**: 434670
- **URL**: https://hackerone.com/reports/434670
- **State**: Closed
- **Severity**: low
- **Submitted**: 2018-11-06T02:59:55.828Z
- **Disclosed**: 2019-03-22T17:16:27.256Z

## Reporter
- **Username**: bluedangerforyou
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: hannob

## Vulnerability Information
Text injection possible at https://media.hboeck.de


if we craft url like this:

https://media.hboeck.de/?c=http://www.example.com

We can see the output on web app.

## Impact

Defacement of website by following crafted link

## Attachments
No attachments
