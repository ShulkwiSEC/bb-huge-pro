---
title: "Open Redirect"
type: raw-vuln-report
source: hackerone
program: semrush
platform_id: "311330"
url: https://hackerone.com/reports/311330
severity: low
state: closed
published: 2018-12-07
submitted: 2018-02-01
fetched_at: 2026-11-04
immutable: true
---

# Open Redirect

## Report Details
- **Report ID**: 311330
- **URL**: https://hackerone.com/reports/311330
- **State**: Closed
- **Severity**: low
- **Submitted**: 2018-02-01T13:55:21.350Z
- **Disclosed**: 2018-12-07T13:56:06.446Z

## Reporter
- **Username**: ankit_singh
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: semrush

## Vulnerability Information
Open Redirect on  https://www.semrush.com/

User can be redirect to malicious site 
POC:  https://www.semrush.com/redirect?url=http://bing.com

I hope you know the impact of open redirect and more info refer

https://cwe.mitre.org/data/definitions/601.html

## Impact

User can be redirect to malicious site.

## Attachments
- Screenshot_(42).png
