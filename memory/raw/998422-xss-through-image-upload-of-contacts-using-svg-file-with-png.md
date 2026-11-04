---
title: "XSS through image upload of contacts using svg file with png extension"
type: raw-vuln-report
source: hackerone
program: nextcloud
platform_id: "998422"
url: https://hackerone.com/reports/998422
severity: low
state: closed
published: 2020-12-26
submitted: 2020-10-05
fetched_at: 2026-11-04
immutable: true
---

# XSS through image upload of contacts using svg file with png extension 

## Report Details
- **Report ID**: 998422
- **URL**: https://hackerone.com/reports/998422
- **State**: Closed
- **Severity**: low
- **Submitted**: 2020-10-05T14:20:56.105Z
- **Disclosed**: 2020-12-26T12:20:56.539Z

## Reporter
- **Username**: hitman_47
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: nextcloud

## Vulnerability Information
Hello again, this is a bypass #89487 basically use the same payload file but change the extension to PNG

## Impact

XSS or Open redirect when viewing the image of a contact

## Attachments
- redirectxss.svg.png
