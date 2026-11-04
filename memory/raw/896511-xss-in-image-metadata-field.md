---
title: "XSS in image metadata field"
type: raw-vuln-report
source: hackerone
program: nextcloud
platform_id: "896511"
url: https://hackerone.com/reports/896511
severity: medium
state: closed
published: 2020-08-05
submitted: 2020-06-12
fetched_at: 2026-11-04
immutable: true
---

# XSS in image metadata field

## Report Details
- **Report ID**: 896511
- **URL**: https://hackerone.com/reports/896511
- **State**: Closed
- **Severity**: medium
- **Submitted**: 2020-06-12T07:36:42.819Z
- **Disclosed**: 2020-08-05T07:04:46.222Z

## Reporter
- **Username**: yzy9951
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: nextcloud

## Vulnerability Information
Hi,

Will you confirm the XSS vulnerability blocked by the CSP?

On Nextcloud 19.0.0
1. Upload the PoC.jpg
2. Check the PoC.jpg metadata
3. Need bypass the CSP to trigger it

## Impact

Cross-Site Scripting

## Attachments
- Metadata.png
- PoC.jpg
- XSS.png
