# The Recon Engine

24 deterministic stages. No AI tokens. Each stage commits its output atomically, so a crash or a closed laptop resumes
where it stopped.

| Phase | Stages |
|---|---|
| Find assets | discovery, liveness, asset_intel, cloud_assets |
| Map the surface | port_scan, tech_fingerprint, historical_urls, js_discovery |
| Dig | dir_bruteforce, content_fuzz, source_leaks, api_discovery, static_files |
| Read the JavaScript | js_secret_mining, js_endpoints, js_deep |
| Probe | takeover_scan, param_mining, vuln_probes, cve_match, cve_verify, misconfig_scan, fuzz_bypass |
| Watch | change_monitor |

**Eleven stages are policy-gated:** they only run when the program's rules explicitly allow scanning.

## What you get

**Leads**, not findings. A hit needs content proof (a real OpenAPI document, a real `.git/HEAD`, archive magic bytes),
never just a status code. Secrets are stored masked and stay unverified. In the Target tab each lead shows its severity,
evidence and a suggested next step; you decide what becomes a finding.

More: [Recon engine docs](https://github.com/ShulkwiSEC/bb-huge-pro/blob/main/documentations/system/20-recon-engine.md) · [add a stage](https://github.com/ShulkwiSEC/bb-huge-pro/blob/main/CONTRIBUTING.md)
