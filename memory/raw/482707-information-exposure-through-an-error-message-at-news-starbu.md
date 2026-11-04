---
title: "Information Exposure Through an Error Message at news.starbucks.com"
type: raw-vuln-report
source: hackerone
program: starbucks
platform_id: "482707"
url: https://hackerone.com/reports/482707
severity: medium
state: closed
published: 2019-01-31
submitted: 2019-01-19
fetched_at: 2026-11-04
immutable: true
---

# Information Exposure Through an Error Message at news.starbucks.com

## Report Details
- **Report ID**: 482707
- **URL**: https://hackerone.com/reports/482707
- **State**: Closed
- **Severity**: medium
- **Submitted**: 2019-01-19T21:07:41.840Z
- **Disclosed**: 2019-01-31T18:39:42.055Z

## Reporter
- **Username**: seytan6161
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: starbucks

## Vulnerability Information
I've discovered Information Exposure Through an Error Message
 on your system POC link:

https://news.starbucks.com/cms/index.php?/cp/login/forgotten_password_form=http://evil.com/?id=test-test

Vulnerable url --> https://news.starbucks.com/cms/index.php?/cp/login/forgotten_password_form=http://evil.com/?id=test-test

Proof screenshot attached.

## Impact

Impact references:

https://cwe.mitre.org/data/definitions/209.html

Best regards

## Attachments
- sql-error.JPG
