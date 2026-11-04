---
title: "Sensitive API Key Leakage"
type: raw-vuln-report
source: hackerone
program: aws_vdp
platform_id: "3017105"
url: https://hackerone.com/reports/3017105
severity: medium
state: closed
published: 2025-03-04
submitted: 2025-02-27
fetched_at: 2026-11-04
immutable: true
---

# Sensitive API Key Leakage

## Report Details
- **Report ID**: 3017105
- **URL**: https://hackerone.com/reports/3017105
- **State**: Closed
- **Severity**: medium
- **Submitted**: 2025-02-27T18:43:25.304Z
- **Disclosed**: 2025-03-04T13:48:38.070Z

## Reporter
- **Username**: hemant1
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: aws_vdp

## Vulnerability Information
Vulnerability: AWS Sensitive Keys Leakage

Details : the AWS Access Key & Secret Key is leaked in a Public GitHub Repository located at : 

Repository located at : 
█████████

Steps To Reproduce:

Go to :
██████

In the middle of this file you can see the Keys

Please see the attached screenshot also.

## Impact

Impact of This Vulnerability :
Any attacker who got access to these key can perform the arbitrary or malicious action on behalf of the authenticated user with same privilege and as unauthorized users can potentially access AWS resources, perform actions, and incur charges.

## Attachments
No attachments
