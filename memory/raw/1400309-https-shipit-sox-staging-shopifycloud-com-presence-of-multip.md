---
title: "[https://shipit-sox-staging.shopifycloud.com] Presence of multiple vulnerabilities present in Ruby On Rails"
type: raw-vuln-report
source: hackerone
program: shopify
platform_id: "1400309"
url: https://hackerone.com/reports/1400309
severity: none
state: closed
published: 2022-04-16
submitted: 2021-11-15
fetched_at: 2026-11-04
immutable: true
---

# [https://shipit-sox-staging.shopifycloud.com] Presence of multiple vulnerabilities present in Ruby On Rails

## Report Details
- **Report ID**: 1400309
- **URL**: https://hackerone.com/reports/1400309
- **State**: Closed
- **Severity**: none
- **Submitted**: 2021-11-15T07:16:46.255Z
- **Disclosed**: 2022-04-16T17:19:48.676Z

## Reporter
- **Username**: beastglatisant
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: shopify

## Vulnerability Information
https://shipit-sox-staging.shopifycloud.com seems to be running 6.0.0 < rails < 6.0.3.2 which is prone to multiple vulnerabilities via csrf including open redirect, xss & rce as reported at https://hackerone.com/reports/904059

## Impact

presence of multiple vulnerabilities can cause wide variety of damage.

## Attachments
- xss_(2).html
- redirect_(2).html
