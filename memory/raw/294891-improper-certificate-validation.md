---
title: "Improper Certificate Validation"
type: raw-vuln-report
source: hackerone
program: portswigger
platform_id: "294891"
url: https://hackerone.com/reports/294891
severity: low
state: closed
published: 2018-01-02
submitted: 2017-12-04
fetched_at: 2026-11-04
immutable: true
---

# Improper Certificate Validation

## Report Details
- **Report ID**: 294891
- **URL**: https://hackerone.com/reports/294891
- **State**: Closed
- **Severity**: low
- **Submitted**: 2017-12-04T08:46:37.830Z
- **Disclosed**: 2018-01-02T09:02:23.711Z

## Reporter
- **Username**: srssingh
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: portswigger

## Vulnerability Information
1) Obtained a key from PortSwigger official site.

2) Downloaded latest version of burp 1.7.29 from PortSwigger and activated license.

3) Downloaded previous version of burp v1.7.17 and used same key for the activation.

And, I was able to activate license on the old version of BurpSuite.

## Impact

Single license can be used for multiple users.

## Attachments
- key_import.png
- license.png
- v1.7.29.png
- v1.7.17.png
