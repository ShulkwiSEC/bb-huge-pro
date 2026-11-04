---
title: "[Admin Panel] CSRF to resume/pause runner"
type: raw-vuln-report
source: hackerone
program: gitlab
platform_id: "415238"
url: https://hackerone.com/reports/415238
severity: low
state: closed
published: 2020-12-01
submitted: 2018-09-27
fetched_at: 2026-11-04
immutable: true
---

# [Admin Panel] CSRF to resume/pause runner

## Report Details
- **Report ID**: 415238
- **URL**: https://hackerone.com/reports/415238
- **State**: Closed
- **Severity**: low
- **Submitted**: 2018-09-27T10:33:53.541Z
- **Disclosed**: 2020-12-01T04:34:15.871Z

## Reporter
- **Username**: ngalog
- **Name**: N/A

## Team
- **Name**: N/A
- **Handle**: gitlab

## Vulnerability Information
Hi, 

Just found a CSRF in admin panel of gitlab instance to pause/resume runner.

## Steps to reproduce
- http://{gitlab_instance}/admin/runners/:runner_id/resume
- http://{gitlab_instance}/admin/runners/:runner_id/pause

Video:
███████
password: `██████████`

## Impact

Just found a CSRF in admin panel of gitlab instance to pause/resume runner.

## Attachments
No attachments
