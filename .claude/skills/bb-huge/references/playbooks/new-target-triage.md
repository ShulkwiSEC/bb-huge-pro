# Playbook: new-target-triage

**Goal:** turn a fresh in-scope target into a ranked, tool-verified attack surface in the portal.
**Owner:** lead orchestrator dispatching specialists. **Tool-first** (`../tool-arsenal.md`).

## Preconditions
- Program brief read (`bb_get_program_brief`), scope/policy loaded, `bb_get_recon_summary` checked
  (don't re-run recon that exists).

## Stages
1. **recon-agent** — subdomain enum + live hosts + crawl + one nuclei pass.
   Tools: `subfinder`, `amass -passive`, `dnsx`, `httpx -tech-detect`, `naabu`, `katana`, `gau`,
   `waybackurls`, `nuclei` (single pass — no rate-escalating reruns, per lead memory).
   Output: `recon/<target>/` (subs, live hosts json, urls, nuclei).
2. **js-recon-hunter** — mine JS bundles for endpoints/params/verified secrets. (parallel with 1's
   tail once live hosts exist.) Output: deduped endpoints + verified secrets (redacted).
3. **exposure-hunter** — subdomain-takeover + exposed panels/files + public secret leaks over the
   host list. Tools: `nuclei -tags takeover,exposure`, `subzy`, `ffuf` raft-files, `trufflehog`.

## Aggregation
Lead persists assets/endpoints, then ranks surface by: auth complexity, ID-bearing endpoints, APIs,
upload/fetch features, tech with known CVEs, and any verified secret/takeover (promote immediately).

## Stop conditions
- 5-minute kill: all hosts 403/static, no ID-params, no API, no interesting JS → report limited
  surface, recommend another target.
- Any confirmed takeover / verified live secret → jump straight to **confirm-and-report**.

## Handoff out
Ranked surface + "recommended first hunt focus" → **full-web-assessment**.
