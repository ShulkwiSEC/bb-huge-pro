---
title: "Open redirect at https://inventory.upserve.com/http://google.com/"
type: raw-vuln-report
source: hackerone
program: upserve
platform_id: "469803"
url: https://hackerone.com/reports/469803
severity: medium
state: closed
published: 2019-06-07
submitted: 2018-12-18
fetched_at: 2026-11-04
immutable: true
---

# Open redirect at https://inventory.upserve.com/http://google.com/

## Report Details
- **Report ID**: 469803
- **URL**: https://hackerone.com/reports/469803
- **State**: Closed
- **Severity**: medium
- **Submitted**: 2018-12-18T22:35:48.534Z
- **Disclosed**: 2019-06-07T11:24:28.766Z

## Reporter
- **Username**: stankoja
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: upserve

## Vulnerability Information
The following URL is vulnerable to an open redirect (it will redirect to stanko.sh):

https://inventory.upserve.com/http://stanko.sh/

## Impact

Users could get redirected to malicious domain.

## Attachments
No attachments
