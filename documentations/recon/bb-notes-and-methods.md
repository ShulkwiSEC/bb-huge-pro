---
title: "Notes and methods"
tags:
  - Recon
  - Playbook
---

# Notes and methods

## Open items

- Feed newly discovered assets (wildcards, domains, subdomains) into the
  [automated reconnaissance pipeline](automated-reconnaissance.md) in real time, skipping out-of-scope assets.
  Status: shipped for hosts found by historical URLs (auto-delta runs); see that doc for the kill switch and batch cap.
- Try to bypass 403-restricted but promising endpoints with `fuzzhttpbypass`. Status: not wired into the pipeline; manual tool.

## fuzzhttpbypass

Only run against in-scope targets, at a low rate.

```bash
fuzzhttpbypass -u https://example.test/admin --success-regex 'Admin Dashboard'
fuzzhttpbypass -L urls.txt --rate 2 --concurrency 2 --json results.json
fuzzhttpbypass -u https://example.test/admin --header 'Authorization: Bearer TOKEN' --cookie 'session=VALUE'
fuzzhttpbypass -u https://example.test/admin --checks paths headers -i 10.0.0.1
fuzzhttpbypass -u https://example.test/api/admin -X POST -d '{"action":"read"}' --header 'Content-Type: application/json'
fuzzhttpbypass -u https://example.test/admin --checks auth --bearer TOKEN --cookie-value admin
fuzzhttpbypass -u 'https://example.test/admin?authenticated=no' --checks auth --success-regex 'Admin Dashboard'
fuzzhttpbypass -u https://example.test/admin --checks headers --identity root
```
