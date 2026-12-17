---
title: "Automated reconnaissance"
tags:
  - Recon
  - Tooling
---

# Automated reconnaissance

How bb-huge turns a program's scope into assets, findings leads and a per-asset result page.
Source of truth: `app/pipelines/checkpoint/state.py` (`STAGES`, `OUTPUT_FILES`). Original idea: ReconX.

## Flow

```text
Program scope (portal scope_in / scope.yaml)  -- out-of-scope patterns always win
        ↓  one run per in-scope root (wildcard domain or URL)
discovery          subfinder, assetfinder, amass
        ↓
liveness           dnsx (DNS) + httpx (HTTP probe, screenshots)
        ↓
port_scan          naabu                         policy-gated
        ↓
tech_fingerprint   whatweb (+ httpx tech)
        ↓
cve_match          NVD, version-exact
        ↓
historical_urls    katana, gau, waybackurls, cdx, theHarvester
        ↓
dir_bruteforce     dirb + common.txt             policy-gated (caps 10 hosts/run)
        ↓
js_discovery       subjs
        ↓
js_secret_mining   JS fetch + patterns + trufflehog3
        ↓
param_mining       ParamSpider; Arjun if policy allows (caps 15 hosts/run)
        ↓
cve_verify         nuclei, exact CVE templates   policy-gated
        ↓
misconfig_scan     nuclei                        policy-gated
        ↓
Outputs: programs/<slug>/pipelines/<run_id>/*.jsonl, programs/<slug>/recon/<folder>/ (TXT + dossier),
         portal DB (assets, endpoints, recon entries)
```

Policy-gated stages skip themselves when the program forbids scanning. Runs are checkpointed
(`programs/<slug>/pipelines/.state/<run_id>.json`) and resumable.

## Real-time processing of new assets

- Discovered assets (domains, subdomains, wildcards) flow through the same stages. Anything out of scope is dropped by the scope guard.
- **Auto-scan of newly found hosts:** when a run completes, hosts surfaced by historical URLs that liveness never checked, that are not already assets or run targets, and that pass the scope guard each get their own run immediately (`spawn_delta_runs`, `app/pipelines/background.py`).
  - `BB_AUTO_SCAN_DELTA=0` disables it; `BB_AUTO_SCAN_DELTA_BATCH` (default 25) caps runs per completion.
- No queue and no cross-program serialization: scans start immediately and heavy tools self-throttle.

## Per-asset result page

Click an asset row on the program's Assets tab to open that host's own stage-by-stage results
(`?asset=<host>`, fragment `asset`, `app/services/asset_detail.py`):

- rows from each run's stage files filtered by host (js-findings by bundle host, misconfig by host/matched-at, js-urls by found_on),
- the host's rollup from `recon/dossier.json`.

A missing entry is not proof the host is clean: dir brute force and parameter mining are capped per run.

Assets are listed promise-first: live and answering, then version-matched CVEs, then interesting flags, then name.
