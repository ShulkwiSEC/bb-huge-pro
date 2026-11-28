# Changelog

All notable changes. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Changed (hunt graph rework, schema v9)
- **The hunt graph is now a typed knowledge graph, not a hyperlink graph.** Edges come from a predicate registry
  (`app/services/graph_ontology.py`) with domain/range checks, properties, evidence, confidence, derivation
  (`observed`, `inferred`, `structural`, `human`) and bi-temporal validity (`valid_at` / `invalid_at`). Nodes now
  cover endpoints, parameters/data fields, identities, techniques, outcomes, hypotheses, findings, webhooks, actions,
  signals and evidence, and every node is reconnected through a typed edge. Inferred links render dashed amber in the UI.
- **Chain inference** (`app/services/graph_infer.py`): data-flow edges (`LEAKS_FIELD_FROM_INPUT`,
  `SATISFIES_REQUIRED_PARAM`), cross-host hops (`ENABLES_CROSS_HOST_CHAIN`) and `COMPLETES_ATTACK_CHAIN` to an
  outcome, queryable as attack-chain paths through `bb_graph_query`, `bb.py` and the graph tab.
- **Ingest-adapter contract** (`app/services/graph_ingest.py`, documented in `documentations/system/20-recon-engine.md`):
  skills, memory and payloads plug in by emitting episodes of entities and facts. Only the contract exists today.
- Old graphs rebuild cleanly on the schema bump; manual/human assertions still survive rebuilds; `_safe_record`
  redaction is unchanged.
- New tests: `tests/test_graph_*.py` (ontology, ingest, infer, temporal, query, edge cases, review fixes, and the acme-demo chain end to end).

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
