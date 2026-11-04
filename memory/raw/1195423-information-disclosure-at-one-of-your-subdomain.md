---
title: "Information Disclosure at one of your subdomain"
type: raw-vuln-report
source: hackerone
program: sifchain
platform_id: "1195423"
url: https://hackerone.com/reports/1195423
severity: none
state: closed
published: 2021-12-09
submitted: 2021-05-13
fetched_at: 2026-11-04
immutable: true
---

# Information Disclosure at one of your subdomain

## Report Details
- **Report ID**: 1195423
- **URL**: https://hackerone.com/reports/1195423
- **State**: Closed
- **Severity**: none
- **Submitted**: 2021-05-13T09:51:50.247Z
- **Disclosed**: 2021-12-09T17:52:38.121Z

## Reporter
- **Username**: omemishra
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: sifchain

## Vulnerability Information
Dear Team,

Hope you are doing very well and safe.
I was looking into your application and i find some bugs on your application which is disclosing internal port and also the ips.

That can leads an attacker to do lots of serious attacks.

Please verify:-
https://rpc.sifchain.finance/
https://rpc-testnet.sifchain.finance/
https://rpc.sifchain.finance/net_info?
https://rpc-testnet.sifchain.finance/net_info?

## Impact

1. Critical information disclosure leads an attacker to do direct attack on your services and origin ip.

Thanks & Regards
Ome

## Attachments
No attachments
