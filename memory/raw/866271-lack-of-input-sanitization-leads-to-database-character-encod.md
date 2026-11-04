---
title: "Lack of Input sanitization leads to database Character encoding configuration Disclosure"
type: raw-vuln-report
source: hackerone
program: unikrn
platform_id: "866271"
url: https://hackerone.com/reports/866271
severity: low
state: closed
published: 2020-08-07
submitted: 2020-05-05
fetched_at: 2026-11-04
immutable: true
---

# Lack of Input sanitization leads to database Character encoding configuration Disclosure

## Report Details
- **Report ID**: 866271
- **URL**: https://hackerone.com/reports/866271
- **State**: Closed
- **Severity**: low
- **Submitted**: 2020-05-05T06:59:46.406Z
- **Disclosed**: 2020-08-07T08:48:39.733Z

## Reporter
- **Username**: l_user
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: unikrn

## Vulnerability Information
Summary:
Email Input field during Register is not properly sanitized leads to sql error 

 Steps To Reproduce:
   During Register use '💩' character in email field

## Impact

Information Exposure Through an Error Message
███████

## Attachments
No attachments
