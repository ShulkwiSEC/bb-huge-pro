---
title: "Cross Site Scripting (Reflected) on https://www.acronis.cz/dotaznik/roadshow-2020/"
type: raw-vuln-report
source: hackerone
program: acronis
platform_id: "1081747"
url: https://hackerone.com/reports/1081747
severity: low
state: closed
published: 2024-08-26
submitted: 2021-01-19
fetched_at: 2026-11-04
immutable: true
---

# Cross Site Scripting (Reflected) on https://www.acronis.cz/dotaznik/roadshow-2020/

## Report Details
- **Report ID**: 1081747
- **URL**: https://hackerone.com/reports/1081747
- **State**: Closed
- **Severity**: low
- **Submitted**: 2021-01-19T17:01:25.038Z
- **Disclosed**: 2024-08-26T15:32:37.323Z

## Reporter
- **Username**: darkdream
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: acronis

## Vulnerability Information
You can post javascript code in form fields  
## Summary
[add summary of the vulnerability]

## Steps To Reproduce
[add details for how we can reproduce the issue]
steps :
1-go to vulnerability link : https://www.acronis.cz/dotaznik/roadshow-2020/
2- enter this javascript   code    "><script>alert(1);</script>     in  form field 
  1. [add step]
  1. [add step]
  1. [add step]

## Recommendations
[add details for how to fix or at least mitigate the issue]

## Impact

If an attacker can control a script that is executed in the victim's browser

## Attachments
No attachments
