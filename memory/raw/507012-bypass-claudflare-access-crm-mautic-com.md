---
title: "bypass Claudflare access crm.mautic.com"
type: raw-vuln-report
source: hackerone
program: unikrn
platform_id: "507012"
url: https://hackerone.com/reports/507012
severity: none
state: closed
published: 2019-04-05
submitted: 2019-03-08
fetched_at: 2026-11-04
immutable: true
---

# bypass Claudflare access crm.mautic.com

## Report Details
- **Report ID**: 507012
- **URL**: https://hackerone.com/reports/507012
- **State**: Closed
- **Severity**: none
- **Submitted**: 2019-03-08T23:55:17.115Z
- **Disclosed**: 2019-04-05T09:25:33.587Z

## Reporter
- **Username**: b4a1d31dd4acbccc47b8072
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: unikrn

## Vulnerability Information
Hi @unikrn!

Hello, I see that when you switch to the crm,unikrn.com, login attempts are filtered by Claudflare Access
to avoid brute-force account attacks, but we can ByPASS Claudflare access. Example:

https://crm.unikrn.com/oauth/v2/authorize_login

## Impact

having accounts, we can easily get into the admin area

## Attachments
No attachments
