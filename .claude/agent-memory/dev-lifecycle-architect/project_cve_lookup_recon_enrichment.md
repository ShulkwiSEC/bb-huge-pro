---
name: project-cve-lookup-recon-enrichment
description: opt-in NVD CVE lookup added as a manual recon-agent tool, 2026-09-19
metadata:
  type: project
---

Ported the CVE-matching core of `/data/Work/emmu/core/bugbounty/web/scanner/cve_lookup.py`
(a different, unrelated framework — only this one self-contained module was
worth taking) into `app/cve_lookup.py`. New surface: `POST
/api/v1/programs/<pid>/recon/cve-lookup` (`{"tech", "version"}` or
`{"recon_entry_id"}`) and MCP tool `bb_recon_cve_lookup`.

**Why:** operator asked for opt-in CVE enrichment on fingerprinted recon tech,
explicitly as a manual lookup tool (scriptkid.md doctrine — tools augment
reasoning, they don't auto-run against unscoped data), not a background scanner
wired into the agent-driven recon pipeline (`app/recon_pipeline/`, see
[[project_recon_pipeline_modular_split]]).

**How to apply:** no migration/persistence added — results are NVD-live with an
in-process 6h TTL cache only (matches the source module's cache design), same
as the ladder would pick for a first cut. If a future request asks to persist
matched CVEs (e.g. attach to a Finding/ReconEntry), add a new additive
migration per `app/migrations.py` convention rather than editing this one.
HTTP client choice: see [[reference_http_client_convention_split]].
