---
title: "Notify user about password change"
type: raw-vuln-report
source: hackerone
program: weblate
platform_id: "223609"
url: https://hackerone.com/reports/223609
severity: low
state: closed
published: 2017-05-17
submitted: 2017-04-24
fetched_at: 2026-11-04
immutable: true
---

# Notify user about password change

## Report Details
- **Report ID**: 223609
- **URL**: https://hackerone.com/reports/223609
- **State**: Closed
- **Severity**: low
- **Submitted**: 2017-04-24T23:29:21.806Z
- **Disclosed**: 2017-05-17T18:14:12.437Z

## Reporter
- **Username**: amsda
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: weblate

## Vulnerability Information
Hi,

There is an issue with password reset functionality with Weblate: user is not receiving notification when he reset password.

Good thing: when user change his info like profile update, password change. User get email notification for password change etc.

Issue: user not always gets a notification about password change. When user change his password then a notification is not send to the user.

It is good practice to always send email notification for user when a password change.

Please let me know if more details required.

thanks

## Attachments
No attachments
