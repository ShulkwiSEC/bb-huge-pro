---
title: "memory allocator fails to realloc small block to large one"
type: raw-vuln-report
source: hackerone
program: ibb
platform_id: "159992"
url: https://hackerone.com/reports/159992
state: closed
published: 2019-10-14
submitted: 2016-08-17
fetched_at: 2026-11-04
immutable: true
---

# memory allocator fails to realloc small block to large one

## Report Details
- **Report ID**: 159992
- **URL**: https://hackerone.com/reports/159992
- **State**: Closed
- **Severity**: N/A
- **Submitted**: 2016-08-17T09:08:07.009Z
- **Disclosed**: 2019-10-14T03:30:59.404Z

## Reporter
- **Username**: tinduong
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: ibb

## Vulnerability Information
https://bugs.php.net/bug.php?id=72742

Because the root cause of the vulnerability is occurred in allocation routines, it can affect to lots of functions.

## Attachments
No attachments
