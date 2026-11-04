---
title: "SignUp using Fake Email"
type: raw-vuln-report
source: hackerone
program: nextcloud
platform_id: "664200"
url: https://hackerone.com/reports/664200
state: closed
published: 2019-08-02
submitted: 2019-07-31
fetched_at: 2026-11-04
immutable: true
---

# SignUp using Fake Email

## Report Details
- **Report ID**: 664200
- **URL**: https://hackerone.com/reports/664200
- **State**: Closed
- **Severity**: N/A
- **Submitted**: 2019-07-31T08:19:02.886Z
- **Disclosed**: 2019-08-02T08:29:13.360Z

## Reporter
- **Username**: j4tayu
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: nextcloud

## Vulnerability Information
In this trial I used the email 'ardi@ardi.ardi' and after pressing the SIGN UP button it will automatically redirect to https://ppp.woelkli.com/apps/preferred_providers/password/set/emailfakeforregister/H2qlEWHxQ3yiJgCsEXkR8, not through the account verification process first.

For full the link PoC can see on the link this: https://drive.google.com/file/d/1VX5MBh7WR__Zj2lIup4TtS81VawPy0F7/view?usp=drivesdk

Thank you.

## Impact

This will enable someone to create multiple accounts at once without verification.

## Attachments
No attachments
