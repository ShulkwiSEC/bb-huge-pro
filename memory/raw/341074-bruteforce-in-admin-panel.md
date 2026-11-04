---
title: "Bruteforce in admin panel"
type: raw-vuln-report
source: hackerone
program: nextcloud
platform_id: "341074"
url: https://hackerone.com/reports/341074
severity: high
state: closed
published: 2020-01-31
submitted: 2018-04-20
fetched_at: 2026-11-04
immutable: true
---

# Bruteforce in admin panel

## Report Details
- **Report ID**: 341074
- **URL**: https://hackerone.com/reports/341074
- **State**: Closed
- **Severity**: high
- **Submitted**: 2018-04-20T12:29:20.072Z
- **Disclosed**: 2020-01-31T14:19:03.274Z

## Reporter
- **Username**: shawalkhan
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: nextcloud

## Vulnerability Information
Hello there,
Admin panel of your website (https://nextcloud.com/wp-login.php) is vulnerable to bruteforce attacks as their is no rate-limiting.

## Impact

Can gain access to admin panel.
To fix this, Just add rate limiting.

## Attachments
No attachments
