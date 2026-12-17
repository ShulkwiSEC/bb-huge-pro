---
title: Recon Stages & Policy Matrix
description: Live auto-generated matrix of every bb-huge recon stage, its policy gate tool, default rate ceiling, and worked policy verdicts.
tags:
  - Recon
  - Policy & Scope
  - Reference
---

# Recon Stages & Policy Matrix

!!! info "Live from source code (24 stages)"
    Generated automatically on every build from `app/pipelines/checkpoint/state.py`, `app/pipelines/checkpoint/policy.py`, and `scripts/tool_policy.py`: **24 total stages** (11 strictly policy-gated, 1 hybrid, 12 passive/rate-capped).

## All stages in execution order

| # | Stage | Gate class | Policy tool | Default rate ceiling |
|---:|---|---|---|---|
| 1 | `discovery` | :material-check-circle: `passive · always safe` | — | passive / policy ceiling |
| 2 | `liveness` | :material-speedometer: `passive · rate-capped` | `httpx` | passive / policy ceiling |
| 3 | `port_scan` | :material-shield-alert: `policy-gated` | `naabu` | `25.0 req/s` |
| 4 | `tech_fingerprint` | :material-speedometer: `passive · rate-capped` | `whatweb` | passive / policy ceiling |
| 5 | `asset_intel` | :material-speedometer: `passive · rate-capped` | `wafw00f` | passive / policy ceiling |
| 6 | `takeover_scan` | :material-shield-alert: `policy-gated` | `subzy` | `5.0 req/s` |
| 7 | `cve_match` | :material-check-circle: `passive · always safe` | — | passive / policy ceiling |
| 8 | `historical_urls` | :material-speedometer: `passive · rate-capped` | `katana` | passive / policy ceiling |
| 9 | `js_discovery` | :material-speedometer: `passive · rate-capped` | `subjs` | passive / policy ceiling |
| 10 | `dir_bruteforce` | :material-shield-alert: `policy-gated` | `dirb` | `5.0 req/s` |
| 11 | `content_fuzz` | :material-shield-alert: `policy-gated` | `ffuf` | `5.0 req/s` |
| 12 | `api_discovery` | :material-shield-alert: `policy-gated` | `apiprobe` | `3.0 req/s` |
| 13 | `source_leaks` | :material-shield-alert: `policy-gated` | `git-dumper` | `3.0 req/s` |
| 14 | `js_endpoints` | :material-speedometer: `passive · rate-capped` | `jsluice` | passive / policy ceiling |
| 15 | `js_secret_mining` | :material-speedometer: `passive · rate-capped` | `httpx` | passive / policy ceiling |
| 16 | `js_deep` | :material-speedometer: `passive · rate-capped` | `jsluice` | passive / policy ceiling |
| 17 | `static_files` | :material-shield-alert: `policy-gated` | `staticprobe` | `3.0 req/s` |
| 18 | `param_mining` | :material-shield-half-full: `hybrid (active gated)` | `arjun` | `2.0 req/s` |
| 19 | `vuln_probes` | :material-shield-alert: `policy-gated` | `dalfox` | `3.0 req/s` |
| 20 | `cve_verify` | :material-shield-alert: `policy-gated` | `nuclei` | `5.0 req/s` |
| 21 | `misconfig_scan` | :material-shield-alert: `policy-gated` | `nuclei` | `10.0 req/s` |
| 22 | `fuzz_bypass` | :material-shield-alert: `policy-gated` | `fuzzhttpbypass` | `3.0 req/s` |
| 23 | `cloud_assets` | :material-check-circle: `passive · always safe` | — | passive / policy ceiling |
| 24 | `change_monitor` | :material-check-circle: `passive · always safe` | — | passive / policy ceiling |

## Worked policy-parsing examples (live `tool_policy.py`)

Every verdict below was computed at build time by running `scripts/tool_policy.py` on the exact policy sentence shown:

| Policy excerpt | Tool | Verdict | Deciding quote / reason |
|---|---|---|---|
| “Automated scanners are not allowed.” | `nuclei`<br>template scan | :material-cancel: **DENY** | “Automated scanners are not allowed.” — class template_scan is prohibited by the program's automation/high-volume/scan rules |
| “Limited use of automated scanners is allowed, up to 5 requests per second. Do not attempt brute-force attacks.” | `naabu`<br>port scan | :material-check-circle: **ALLOW_WITH_LIMITS**<br>`≤ 5.0/s` | “Limited use of automated scanners is allowed, up to 5 requests per second.” — program rules explicitly permit scanning; caller rate 5 rps accepted (policy ceiling 5 rps) |
| “Limited use of automated scanners is allowed, up to 5 requests per second. Do not attempt brute-force attacks.” | `dirb`<br>directory brute force | :material-cancel: **DENY** | “Do not attempt brute-force attacks.” — class content_discovery is prohibited by the program's automation/high-volume/scan rules |
| “Do not attempt brute-force attacks. Limited use of automated scanners is allowed, up to 5 requests per second.” | `naabu`<br>port scan | :material-cancel: **DENY** | “Do not attempt brute-force attacks. Limited use of automated scanners is allowed, up to 5 requests per second.” — class port_scan is prohibited by the program's automation/high-volume/scan rules |
| “Please do not send more than 2 requests per second.” | `subfinder`<br>passive discovery | :material-check-circle: **ALLOW**<br>`≤ 2.0/s` | passive class (passive_discovery) — program rules do not prohibit it; explicit rate ceiling 2 rps from program rules (Policy.txt) |
| “Please do not send more than 2 requests per second.” | `naabu`<br>port scan | :material-cancel: **DENY** | class port_scan is active and the program rules contain no explicit scanning permission — fail closed |

Want to compare all 4 example program policies? See [Policy Gate & Scope Guardrail](../guide/rules-and-scope.md#how-tool_policypy-reacts-to-four-real-policies).
