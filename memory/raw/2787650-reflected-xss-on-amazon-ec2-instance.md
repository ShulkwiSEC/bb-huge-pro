---
title: "Reflected XSS on Amazon EC2 Instance"
type: raw-vuln-report
source: hackerone
program: aws_vdp
platform_id: "2787650"
url: https://hackerone.com/reports/2787650
severity: high
state: closed
published: 2024-12-24
submitted: 2024-10-17
fetched_at: 2026-11-04
immutable: true
---

# Reflected XSS on Amazon EC2 Instance

## Report Details
- **Report ID**: 2787650
- **URL**: https://hackerone.com/reports/2787650
- **State**: Closed
- **Severity**: high
- **Submitted**: 2024-10-17T10:41:51.743Z
- **Disclosed**: 2024-12-24T18:09:23.612Z

## Reporter
- **Username**: perigou
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: aws_vdp

## Vulnerability Information
Product: Amazon Elastic Compute Cloud (Amazon EC2)

Vulnerability Type:  Reflected Cross-Site Scripting (XSS)

CVE: CVE-2022-29548
Severity:  Medium

Description:
 A reflected XSS vulnerability was discovered on the Amazon EC2 instance, allowing an attacker to inject malicious JavaScript code, potentially leading to unauthorized access to sensitive data or system compromise.
Proof of Concept:

URL: ███████);alert(document.domain)//

## Impact

## The payload is injected into the errorCode parameter, which is reflected back to the user without proper validation or sanitization. This allows an attacker to execute arbitrary JavaScript code in the context of the vulnerable page

## Attachments
No attachments
