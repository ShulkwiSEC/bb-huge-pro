---
title: "Information Exposure Through Directory Listing - https://apps.nextcloud.com/static/"
type: raw-vuln-report
source: hackerone
program: nextcloud
platform_id: "403909"
url: https://hackerone.com/reports/403909
severity: low
state: closed
published: 2019-01-07
submitted: 2018-09-01
fetched_at: 2026-11-04
immutable: true
---

# Information Exposure Through Directory Listing - https://apps.nextcloud.com/static/

## Report Details
- **Report ID**: 403909
- **URL**: https://hackerone.com/reports/403909
- **State**: Closed
- **Severity**: low
- **Submitted**: 2018-09-01T18:36:58.769Z
- **Disclosed**: 2019-01-07T11:55:08.996Z

## Reporter
- **Username**: ismailtsdelen
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: nextcloud

## Vulnerability Information
Hi Security Team,

Url : https://apps.nextcloud.com/static/assets/
Dork : site:nextcloud.com intitle:index.of

Hello I am Ismail Tasdelen. I was testing directory security and I saw many directories open.

Thanks

## Impact

A directory listing is inappropriately exposed, yielding potentially sensitive information to attackers.  This is a motive source for attackers.

## Attachments
- Screenshot_from_2018-09-01_14-36-43.png
