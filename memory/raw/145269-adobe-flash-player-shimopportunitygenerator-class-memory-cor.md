---
title: "Adobe Flash Player ShimOpportunityGenerator class Memory Corruption Vulnerability"
type: raw-vuln-report
source: hackerone
program: ibb
platform_id: "145269"
url: https://hackerone.com/reports/145269
state: closed
published: 2019-11-12
submitted: 2016-06-17
fetched_at: 2026-11-04
immutable: true
---

# Adobe Flash Player ShimOpportunityGenerator class Memory Corruption Vulnerability

## Report Details
- **Report ID**: 145269
- **URL**: https://hackerone.com/reports/145269
- **State**: Closed
- **Severity**: N/A
- **Submitted**: 2016-06-17T01:00:44.444Z
- **Disclosed**: 2019-11-12T09:42:19.623Z

## Reporter
- **Username**: hhj4ck
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: ibb

## Vulnerability Information
I. Summary
Adobe Flash Player is prone to a vulnerability which leads to memory corruption because of improper validation of ShimOpportunityGenerator.configure().
------------------------------------------------------------------
II. Description
Normally, configure() should validates its parameter and returns error in AS3 level if anything goes wrong.
If configure() function is invoked directly with invalid parameter, some inner class instance will be absent, which will cause a memory crash.
------------------------------------------------------------------
III. Credit
Wen Guanxing from Pangu LAB is credited for this vulnerability.

It has been assigned by Adobe as CVE-2016-4153.
https://helpx.adobe.com/security/products/flash-player/apsb16-18.html

## Attachments
- poc.swf
