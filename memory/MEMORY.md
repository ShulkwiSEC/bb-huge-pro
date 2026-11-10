# bbhunt memory

This repository is the Obsidian vault and Graphify corpus. Start here, then
follow links instead of loading whole directories.

```bash
memory/rebuild.sh
graphify query "<question>" --graph graphify-out/graph.json
```

## Maps of content

- [[repo-architecture]] — portal, MCP, harness, workspaces, and source-of-truth boundaries
- [[operator-inbox]] — durable agent-to-operator questions, replies, and Discord boundary
- [[hunt-lifecycle]] — reusable end-to-end bug bounty workflow
- [[knowledge-capture]] — what belongs in the portal, workspace, or memory vault
- [[tool-playbooks]] — installed-tool selection and reusable usage knowledge
- [[snippets/README|script repository]] — reusable scripts, hunt guides, and escalation playbooks
- [[platforms]] — platform-specific constraints and report formats
- [[techniques]] — reusable testing methods
- [[patterns]] — signals suggesting vulnerability classes or attack chains
- [[research]] — external research and durable conclusions
- [[decisions]] — architectural and operational decisions
- [[lessons]] — validated wins, failures, and corrections
- [[programs]] — private program-specific indexes

## Rules

- One note preserves one reusable idea, decision, or lesson.
- Link concepts with double-bracket wikilinks; use properties for stable metadata.
- Portal rows remain authoritative for assets, recon, evidence, and findings.
- Program workspaces hold compact live-hunt execution state in `PROGRESS.md`; Portal remains authoritative for project records and claims.
- Never track credentials, sessions, private raw responses, or graph output.

<!-- AUTO-GENERATED INDEX — do not hand-edit below this line.
     Run `python3 scripts/build_memory_index.py` after adding/removing notes. -->

# Challenges Index

(none)

---

# Pattern Index

## (uncategorized)

- [[patterns/packed-generic-multitenant-mobile-client|Packed generic multi-tenant mobile client with a per-tenant backend]]
- [[patterns/patterns|Patterns]]
- [[patterns/persistent-content-privileged-renderer|Persistent user content reaches a privileged renderer]]
- [[patterns/verint-cloud-wfo-mobile-client|Verint Cloud WFO mobile clients are packed, tenant-config generic apps]]

---

# Technique Index

## (uncategorized)

- [[techniques/bopla-privacy-flag-echo|BOPLA recognition: the response echoes the privacy flag it should enforce]]
- [[techniques/detection-evasion|WAF/IDS Evasion Techniques for Bug Bounty]]
- [[techniques/evidence-collection|Evidence Collection for Bug Bounty Reports]]
- [[techniques/opsec-for-bug-bounty|OPSEC for Bug Bounty Hunters]]
- [[techniques/program-selection|Bug Bounty Program Selection Guide]]
- [[techniques/spa-masked-api-prefix-via-sdk-builder|Resolving SPA-masked API prefixes via SDK URL builder]]
- [[techniques/techniques|Techniques]]

---

# Technologies Index

## android-static

- [[technologies/android-static/apk-analysis-everand|Android static-analysis notes (Everand pass, reusable)]]

## builder-io

- [[technologies/builder-io/fingerprints|Builder.io CMS integration — security patterns (public key + drafts)]]

## cognito

- [[technologies/cognito/dead-ends|Cognito — Dead Ends]]
- [[technologies/cognito/effective-techniques|Cognito — Effective Techniques]]

## fastly-varnish

- [[technologies/fastly-varnish/defensive-behaviors|Fastly + Varnish + Envoy defensive behaviors (observed on Everand/www.everand.com, 2026-11-01)]]

## fusionauth

- [[technologies/fusionauth/dead-ends|Dead Ends]]

## unbounce

- [[technologies/unbounce/fingerprints|Unbounce dangling-subdomain takeover — fingerprint + claim wall]]

## zimbra

- [[technologies/zimbra/dead-ends|Zimbra Dead Ends]]
- [[technologies/zimbra/defensive-behaviors|Zimbra Defensive Behaviors]]
- [[technologies/zimbra/effective-techniques|Zimbra Effective Techniques]]
- [[technologies/zimbra/false-positives|Zimbra False Positives]]
- [[technologies/zimbra/fingerprints|Zimbra Fingerprints]]

---

# Wiki Index

## (uncategorized)

- [[wiki/README|Wiki memory]]

---

# Writeups Index

(none)

---

# Playbook Index

- [[playbooks/README|Playbook memory]]
- [[playbooks/adding-a-platform|Playbook — adding a bug bounty platform to bb-huge]]
- [[playbooks/vuln-case-template|Vulnerability Case Template]]
- [[playbooks/web-testing-checklist|Web Application Testing Checklist]]

---

# Heuristics

- [[heuristics/README|Heuristic memory]]

---

# Tool Knowledge

- [[tools/README|Tool playbooks]]
- [[tools/wpscan|WPScan]]

---

# Snippets

## (uncategorized)

- [[snippets/README|Domain-Driven Human-Agent Hybrid Script Repository]]
- [[snippets/init-repo.sh|Init Repo]]

## catalog

- [[snippets/catalog/README|Method catalog]]
- [[snippets/catalog/_template/README|Method title]]
- [[snippets/catalog/_template/guides/README|How-to-hunt guides]]
- [[snippets/catalog/_template/playbooks/README|Escalation playbooks]]
- [[snippets/catalog/_template/scripts/README|Method scripts]]

---

# Datasets

(none)

---

# Failures

- [[failures/README|Failure memory]]

---

# Observations

- [[observations/README|Observation memory]]

---

# Reasoning

- [[reasoning/README|Reasoning memory]]

---

# Checklists

(none)

---

# Knowledge Bases

- [[kb/allaboutbugbounty/INDEX|allaboutbugbounty (knowledge base)]] — 52 notes; https://github.com/daffainfo/AllAboutBugBounty @ 0a16c9d981a2 (license: unknown (see source repo); ingested 2026-09-15)
- [[kb/howtohunt/INDEX|howtohunt (knowledge base)]] — 92 notes; https://github.com/KathanP19/HowToHunt @ 4c8c23fce6c7 (license: GNU GENERAL PUBLIC LICENSE; ingested 2026-09-15)
- [[kb/payloadsallthethings/INDEX|payloadsallthethings (knowledge base)]] — 207 notes; https://github.com/swisskyrepo/PayloadsAllTheThings @ 3ac27901c711 (license: MIT License; ingested 2026-09-15)
- [[kb/sec-88/INDEX|sec-88 (knowledge base)]] — 305 notes; https://github.com/h0tak88r/Sec-88 @ 62517e99c6e0 (license: unknown (see source repo); ingested 2026-11-10)

---
