# Changelog

All notable changes. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- **Recon engine grows from 13 to 24 stages.** New: `takeover_scan`, `asset_intel`, `cloud_assets`, `content_fuzz`,
  `source_leaks`, `api_discovery`, `js_endpoints`, `js_deep`, `static_files`, `vuln_probes`, `change_monitor`.
- New `discovery` sources: crt.sh, puredns brute force, alterx permutations.
- New crawlers in `historical_urls`: gospider and hakrawler, next to katana.
- **Target tab shows the results as leads.** Host cards carry a severity badge and the priority score counts leads; each
  host has a "Leads from the pipelines" section with evidence and a suggested next step, plus an attack-surface and
  intel summary. New Leads, Intel and Changes panels. `GET /programs/<id>/leads.json` for scripts and agents.
- Community files: README rewrite, CONTRIBUTING, SECURITY, CODE_OF_CONDUCT, SUPPORT, issue forms, PR template, CODEOWNERS,
  CI, Dependabot, NOTICE, positioning and launch kit.

### Changed
- The public site is now a single slide deck: a research-style talk on the policy gate, the scope guard, crash-consistent execution and proof-based detection, with the evaluation numbers. The landing, docs, research and policy-checker pages are gone. The deck is built from the code (`scripts/build_site.py`), its numbers come from `site/data/evaluation.json`, and a test fails if they drift.
- The workflow stage limit rose from 20 to 40.
- `DataTable` cells may carry `data-sort-value`, so severity sorts by rank instead of alphabetically.

### Safety
- Eleven of the 24 stages are policy-gated. A hit needs content proof, secrets are stored masked and stay unverified,
  and pipeline output is leads, never findings.

## [1.0.0]

Initial tagged release.
