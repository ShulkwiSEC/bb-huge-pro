---
title: "Session Fixation At Logout /Session Misconfiguration"
type: raw-vuln-report
source: hackerone
program: gratipay
platform_id: "193556"
url: https://hackerone.com/reports/193556
severity: none
state: closed
published: 2016-12-29
submitted: 2016-12-23
fetched_at: 2026-11-04
immutable: true
---

# Session Fixation At Logout /Session Misconfiguration

## Report Details
- **Report ID**: 193556
- **URL**: https://hackerone.com/reports/193556
- **State**: Closed
- **Severity**: none
- **Submitted**: 2016-12-23T06:30:46.215Z
- **Disclosed**: 2016-12-29T21:19:54.116Z

## Reporter
- **Username**: aa23
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: gratipay

## Vulnerability Information
Dear Suppport Team ,
Commonly After Logout time , session  should destroy and then new session should be created ..
But in your application , it is  not possible and same sessioncookie is there before logout and after logout   from your application  .  For further details please find the  attachment.... 


Ragards,
a23

## Attachments
- Logout1.png
- afterlogout.png
