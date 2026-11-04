---
title: "clickjacking at http://mailboxes.legalrobot-uat.com/"
type: raw-vuln-report
source: hackerone
program: legalrobot
platform_id: "165542"
url: https://hackerone.com/reports/165542
state: closed
published: 2017-09-01
submitted: 2016-09-03
fetched_at: 2026-11-04
immutable: true
---

# clickjacking at http://mailboxes.legalrobot-uat.com/

## Report Details
- **Report ID**: 165542
- **URL**: https://hackerone.com/reports/165542
- **State**: Closed
- **Severity**: N/A
- **Submitted**: 2016-09-03T16:48:28.732Z
- **Disclosed**: 2017-09-01T11:19:25.353Z

## Reporter
- **Username**: amir0ezat
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: legalrobot

## Vulnerability Information
<html>
   <head>
     <title>Clickjack test</title>
   </head>
   <body>
     <center><p>Website is vulnerable to clickjacking!</p></center>
     <center><iframe src="http://mailboxes.legalrobot-uat.com/" width="1000" height="600"></iframe></center>
   </body>
</html>

## Attachments
- clickjacking.jpg
