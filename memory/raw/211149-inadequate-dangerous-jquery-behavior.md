---
title: "Inadequate/dangerous jQuery behavior"
type: raw-vuln-report
source: hackerone
program: gratipay
platform_id: "211149"
url: https://hackerone.com/reports/211149
severity: low
state: closed
published: 2017-04-05
submitted: 2017-03-06
fetched_at: 2026-11-04
immutable: true
---

# Inadequate/dangerous jQuery behavior

## Report Details
- **Report ID**: 211149
- **URL**: https://hackerone.com/reports/211149
- **State**: Closed
- **Severity**: low
- **Submitted**: 2017-03-06T17:29:32.745Z
- **Disclosed**: 2017-04-05T19:54:51.888Z

## Reporter
- **Username**: mhashim29
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: gratipay

## Vulnerability Information
Every text/javascript response gets executed. JQuery 1.10.2 is vulnerable and executes response received.
https://assets.gratipay.com/jquery.min.js?etag=YoBy5yEtsejNrLIrIXUs2g~~

https://github.com/jquery/jquery/issues/2432

## Attachments
- jquery_vulnerability.PNG
