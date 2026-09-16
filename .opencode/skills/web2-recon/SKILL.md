---
name: web2-recon
description: Web2 recon pipeline — subdomain enumeration (subfinder, Chaos API, assetfinder), live host discovery (dnsx, httpx), URL crawling (katana, waybackurls, gau), directory fuzzing (ffuf), JS analysis (LinkFinder, SecretFinder), continuous monitoring (new subdomain alerts, JS change detection, GitHub commit watch). Use when starting recon on any web2 target or when asked about asset discovery, subdomain enum, or attack surface mapping.
sources: community, public_research
---

# WEB2 RECON PIPELINE

Full asset discovery from nothing to a prioritized URL list ready for hunting.

---

## On-Demand Sub-Skills

| Sub-skill | When to load |
|-----------|-------------|
| `core/pipeline.md` | The core recon execution: setup, subdomain enum, DNS resolution, live host discovery, URL crawling, nuclei scanning, attack surface triage, gf patterns, JS analysis, directory fuzzing, target scoring, tech stack detection, 30-minute protocol |
| `core/tools.md` | Continuous monitoring (subdomain alerts, GitHub watch), toolchain fallback (dnsx/httpx crash workarounds), API spec/Swagger/OpenAPI discovery, operator notes (cross-TLD pivot, subdomain wordlists, fingerprinting) |

---

## THE 5-MINUTE RULE

> If a target shows nothing interesting after 5 minutes of recon, move on. Don't burn hours on dead surface.

**5-minute kill signals:**
- All subdomains return 403 or static marketing pages
- No API endpoints visible in URLs
- No JavaScript bundles with interesting endpoint paths
- nuclei returns 0 medium/high findings
- No forms, no authentication, no user data

---

## RELATED SKILLS & CHAINS

- **`offensive-osint`** — When recon needs concrete probes / wordlists / regexes beyond the basic pipeline.
- **`osint-methodology`** — When you need a severity rubric for what you discovered.
- **`hunt-subdomain`** — When recon surfaces stale CNAMEs / dangling DNS.
- **`security-arsenal`** — When the URL set is classified by `gf` and ready for active testing.
- **`bb-methodology`** — When recon completes and Phase 1 transitions to Phase 2 (Mapping).
