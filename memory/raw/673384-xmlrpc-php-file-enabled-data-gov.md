---
title: "xmlrpc.php file enabled - data.gov"
type: raw-vuln-report
source: hackerone
program: gsa_bbp
platform_id: "673384"
url: https://hackerone.com/reports/673384
severity: medium
state: closed
published: 2019-08-19
submitted: 2019-08-14
fetched_at: 2026-11-04
immutable: true
---

# xmlrpc.php file enabled - data.gov

## Report Details
- **Report ID**: 673384
- **URL**: https://hackerone.com/reports/673384
- **State**: Closed
- **Severity**: medium
- **Submitted**: 2019-08-14T11:06:35.606Z
- **Disclosed**: 2019-08-19T17:02:17.833Z

## Reporter
- **Username**: zddw
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: gsa_bbp

## Vulnerability Information
Wordpress that have xmlrpc.php enabled for pingbacks, trackbacks, etc. can be made as a part of a huge botnet causing a major DDOS.  this website www.data.gov has the xmlrpc.php file enabled.

## Impact

This can be automated from multiple hosts and be used to cause a mass DDOS attack on the victim.

## Attachments
- Screenshot_(613).png
