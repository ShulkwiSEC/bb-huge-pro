---
title: "Open Redirect"
type: raw-vuln-report
source: hackerone
program: affirm
platform_id: "1213580"
url: https://hackerone.com/reports/1213580
severity: low
state: closed
published: 2021-08-31
submitted: 2021-05-31
fetched_at: 2026-11-04
immutable: true
---

# Open Redirect

## Report Details
- **Report ID**: 1213580
- **URL**: https://hackerone.com/reports/1213580
- **State**: Closed
- **Severity**: low
- **Submitted**: 2021-05-31T15:09:06.085Z
- **Disclosed**: 2021-08-31T08:48:03.999Z

## Reporter
- **Username**: 0xpugal
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: affirm

## Vulnerability Information
Open Redirect Vulnerability:

URL : https://www.affirm.com/

User can be redirect to malicious site
POC:https://www.affirm.com///google.com/?www.affirm.com/?category=interview&page=2

I hope you know the impact of open redirect and more info refer
https://cwe.mitre.org/data/definitions/601.html

## Impact

User can be redirect to malicious site

## Attachments
- affirm.PNG
- affirm2.PNG
