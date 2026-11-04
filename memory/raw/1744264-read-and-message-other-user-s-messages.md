---
title: "read and message other user's messages"
type: raw-vuln-report
source: hackerone
program: reddit
platform_id: "1744264"
url: https://hackerone.com/reports/1744264
severity: critical
state: closed
published: 2023-05-18
submitted: 2022-10-20
fetched_at: 2026-11-04
immutable: true
---

#  read and message other user's messages

## Report Details
- **Report ID**: 1744264
- **URL**: https://hackerone.com/reports/1744264
- **State**: Closed
- **Severity**: critical
- **Submitted**: 2022-10-20T13:16:16.899Z
- **Disclosed**: 2023-05-18T13:56:34.566Z

## Reporter
- **Username**: beksem35
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: reddit

## Vulnerability Information
go to your account's chat page, stop the request and change the reddit session parameter, now leave the request and you will be able to access the test account's chat screen

send the request to the repeater change the reddit session parameter and send it then you will see the return result is 200

show reply in browser and copy and paste the address into your browser you will access the chat page of your test account

## Impact

other users' chat screen can be accessed
and message can be sent

## Attachments
No attachments
