---
title: "Exposed .bash_history at http://21days2017.mtncameroon.net/.bash_history"
type: raw-vuln-report
source: hackerone
program: mtn_group
platform_id: "801437"
url: https://hackerone.com/reports/801437
severity: medium
state: closed
published: 2022-03-20
submitted: 2020-02-21
fetched_at: 2026-11-04
immutable: true
---

# Exposed .bash_history at http://21days2017.mtncameroon.net/.bash_history

## Report Details
- **Report ID**: 801437
- **URL**: https://hackerone.com/reports/801437
- **State**: Closed
- **Severity**: medium
- **Submitted**: 2020-02-21T06:19:28.491Z
- **Disclosed**: 2022-03-20T05:31:11.037Z

## Reporter
- **Username**: xlife
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: mtn_group

## Vulnerability Information
## Summary:
Dear Security Team,

I found some dangerous urls on your servers that reveal important informations about the servers configuration themself and that are very interesting from a hacker point of view.

## Steps To Reproduce:
http://21days2017.mtncameroon.net/.bash_history

##Remediation

*  disable that kind of function on production server
*  protect them with strong credentials
*   use ip restriction

Best regards,
Vishu10x00 ❤️

## Impact

While this does not represent a real security issue, this reveal important informations about your system and could be used by a malicious user for a future attack.

## Attachments
No attachments
