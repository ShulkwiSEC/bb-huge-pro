---
title: "Broken Access Controls"
type: raw-vuln-report
source: hackerone
program: acronis
platform_id: "833735"
url: https://hackerone.com/reports/833735
severity: none
state: closed
published: 2021-02-09
submitted: 2020-03-29
fetched_at: 2026-11-04
immutable: true
---

# Broken Access Controls

## Report Details
- **Report ID**: 833735
- **URL**: https://hackerone.com/reports/833735
- **State**: Closed
- **Severity**: none
- **Submitted**: 2020-03-29T06:17:24.205Z
- **Disclosed**: 2021-02-09T10:24:54.221Z

## Reporter
- **Username**: lucasandracoli
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: acronis

## Vulnerability Information
The End Point `notary.acronis.com` Blocks access to the panel if you are not an authenticated user.
More is possible to access some functions of the panel by adding the .html at the end

See Poc From Video Below

## Impact

Broken access control vulnerabilities exist when a user can in fact access some resource or perform some action that they are not supposed to be able to access.

## Attachments
- POC.mov
