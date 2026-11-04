---
title: "Cache poisoning for okhttp"
type: raw-vuln-report
source: hackerone
program: square-open-source
platform_id: "137756"
url: https://hackerone.com/reports/137756
state: closed
published: 2016-08-31
submitted: 2016-05-11
fetched_at: 2026-11-04
immutable: true
---

# Cache poisoning for okhttp 

## Report Details
- **Report ID**: 137756
- **URL**: https://hackerone.com/reports/137756
- **State**: Closed
- **Severity**: N/A
- **Submitted**: 2016-05-11T06:54:13.587Z
- **Disclosed**: 2016-08-31T04:05:23.772Z

## Reporter
- **Username**: nvolcz
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: square-open-source

## Vulnerability Information
If an attacker can control the Host header this can be used to poison the cache. This becomes extra dangerous if the library were to be used to build a caching proxy.

## Attachments
- Cache_poisoning_for_okhttp.pdf
