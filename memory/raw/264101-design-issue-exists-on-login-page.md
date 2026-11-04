---
title: "design issue exists on login page"
type: raw-vuln-report
source: hackerone
program: legalrobot
platform_id: "264101"
url: https://hackerone.com/reports/264101
state: closed
published: 2017-08-28
submitted: 2017-08-28
fetched_at: 2026-11-04
immutable: true
---

# design issue exists on login page 

## Report Details
- **Report ID**: 264101
- **URL**: https://hackerone.com/reports/264101
- **State**: Closed
- **Severity**: N/A
- **Submitted**: 2017-08-28T16:57:40.953Z
- **Disclosed**: 2017-08-28T17:48:02.229Z

## Reporter
- **Username**: 1dashunderscore
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: legalrobot

## Vulnerability Information


legalrobot allows an user to set email as password only by resetting password either by logged in and changing it into profile

password changed succesfully 

but the user couldn't log in to the app.legalrobot.com 
because 

js checks with email and password and it states it couldn't be same 

also not allowing the user to log in 

Design issues 

{F216519}



## Attachments
- Screenshot_from_2017-08-28_22-25-59.png
