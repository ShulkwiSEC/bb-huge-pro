---
title: "Weak credentials for nutty.ubnt.com"
type: raw-vuln-report
source: hackerone
program: ui
platform_id: "204052"
url: https://hackerone.com/reports/204052
severity: medium
state: closed
published: 2017-03-29
submitted: 2017-02-07
fetched_at: 2026-11-04
immutable: true
---

# Weak credentials for nutty.ubnt.com

## Report Details
- **Report ID**: 204052
- **URL**: https://hackerone.com/reports/204052
- **State**: Closed
- **Severity**: medium
- **Submitted**: 2017-02-07T00:27:48.129Z
- **Disclosed**: 2017-03-29T13:04:12.495Z

## Reporter
- **Username**: korprit
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: ui

## Vulnerability Information
nutty.ubnt.com has a login link, when clicking on it the user is presented with a login form.  using 'admin' for both username and password results in valid session.

this account allow for the upload of arbitrary files.  I am checking to see if this will allow for further functionality (like a webshell)

## Attachments
- weak_creds1.png
