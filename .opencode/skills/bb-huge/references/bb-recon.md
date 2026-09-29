# bb-recon — Reconnaissance Methodology

Full recon playbook: what to run, in what order, and how to feed results into bb-huge.

> Referenced by: `bb-orchestrator.md`, `bb-operator.md`
> Mentions: `bb-eligible-vulnerabilities.md` (what to look for in recon output)

---

## Recon Philosophy

Recon is not just enumeration — it's building a mental model of the target.
The goal is to find **attack surface that others missed**, not to run the same
tools as everyone else on the same scope.

Log everything into bb-huge as you go. A recon note today becomes
a confirmed finding next week.

**Missing a tool below?** Run `assets/scripts/bb-install-tools.sh`
(works inside Docker via `docker compose exec bb-huge bash ...`, or
standalone — no root needed) to install the whole toolkit in one shot.

---

## Phase 1 — Passive Recon (no direct interaction)

### Subdomain Discovery
```bash
# Certificate transparency
curl "https://crt.sh/?q=%.example.com&output=json" | jq '.[].name_value' | sort -u

# DNS brute force
subfinder -d example.com -all -recursive -o subs.txt
amass enum -passive -d example.com -o amass_subs.txt

# Combine and deduplicate
cat subs.txt amass_subs.txt | sort -u > all_subs.txt
```

### Historical URLs & Parameters
```bash
# Wayback Machine
waybackurls example.com | sort -u > wayback_urls.txt
gau example.com --o gau_urls.txt

# Extract parameters
cat wayback_urls.txt gau_urls.txt | grep "?" | sort -u > params.txt
```

### GitHub / Code Recon
```bash
# Search for secrets, endpoints, credentials
# Queries to use on GitHub:
# org:targetcompany password
# org:targetcompany api_key
# org:targetcompany "example.com" filename:.env
# "example.com" extension:js
```

### ASN / IP Range Discovery
```bash
# Find IP ranges owned by the company
curl "https://api.bgpview.io/search?query_term=TargetCompany" | jq '.data.asns'
# Then enumerate IPs in those ranges
```

---

## Phase 2 — Active Recon

### HTTP Probing (resolve which subdomains are alive)
```bash
cat all_subs.txt | httpx -silent -status-code -title -tech-detect -o live_hosts.txt
```

### Port Scanning (if in scope)
```bash
nmap -iL live_hosts.txt -p 80,443,8080,8443,8888,3000,4000,5000,9000 --open -oN ports.txt
# Full port scan on interesting hosts:
nmap -sV -sC -p- <target_ip> -oN full_scan.txt
```

### Technology Fingerprinting
```bash
# Wappalyzer CLI or whatweb
whatweb -i live_hosts.txt -a 3 --log-brief=tech.txt

# Check response headers manually for:
# X-Powered-By, Server, X-Framework, X-Generator
# Set-Cookie names (JSESSIONID=Java, PHPSESSID=PHP, etc.)
```

### JavaScript Analysis
```bash
# Extract JS files
cat live_hosts.txt | getJS --complete > js_files.txt

# Extract endpoints and secrets from JS
cat js_files.txt | xargs -I{} bash -c 'curl -s {} | grep -oE "(api|endpoint|path)[\"'\'']\s*:\s*[\"'\''][^\"'\'']+[\"'\'']"'

# Secrets scanner
trufflehog filesystem ./downloaded_js/ --only-verified
```

### Directory & Endpoint Discovery
```bash
# Wordlist-based discovery
ffuf -u https://example.com/FUZZ -w /usr/share/seclists/Discovery/Web-Content/raft-large-words.txt \
  -mc 200,301,302,403 -o dirs.json

# API endpoint discovery
ffuf -u https://api.example.com/v1/FUZZ -w /usr/share/seclists/Discovery/Web-Content/api/api-endpoints.txt \
  -H "Authorization: Bearer <your_token>" -mc 200,201,401,403

# Parameter discovery
arjun -u https://example.com/endpoint -oJ params.json
```

---

## Phase 3 — Authentication Surface Mapping

For each auth endpoint, note:
- Login mechanism (password, OTP, SSO, OAuth, magic link)
- Password reset flow — does it use email link? security questions? OTP?
- Registration — email verification required? username enumeration?
- OAuth providers — which? redirect_uri validation?
- MFA — TOTP? SMS? Can it be bypassed?
- Session management — cookie or JWT? expiry?

---

## Recon Output → bb-huge

**Before running any recon yourself, check what's already there:**
`bb_get_recon_summary(program_id)` returns counts by category/kind/method —
if the user has already run subfinder/katana/etc. themselves and imported
the output, don't re-discover the same data one MCP call at a time.

### Bulk import (when you have real tool output — this is the default)

Subdomain lists and URL lists from real tools get large fast. Never call
`bb_add_recon`/`bb_add_endpoint` in a loop for tool output — use the batch
scripts instead, which also auto-create the parent Asset for you:

```bash
python .opencode/skills/bb-huge/scripts/bb-import-subdomains.py all_subs.txt --program-id 1 --source subfinder
python .opencode/skills/bb-huge/scripts/bb-import-endpoints.py wayback_urls.txt --program-id 1 --discovered-by waybackurls
```

Or from the agent directly (no file needed) with `bb_batch_add_recon` /
`bb_batch_add_endpoints` — same dedup semantics, pass the list inline.

**Exploring afterward: always filter/paginate, never dump the whole table.**
Once a program has thousands of recon entries or endpoints, an unfiltered
`bb_list_recon`/`bb_list_endpoints` would try to hand the entire table to
you at once. Use `bb_search_endpoints(program_id, q=...)` for cross-asset
path search, or `q=`/`limit=`/`offset=` on `bb_list_recon`/`bb_list_assets`.
This is deliberately not a vector/semantic search — it's structured data,
plain filtering is the right tool.

### A. Structured Recon Entries (use `bb_add_recon` for one-off finds)

For a single asset discovered ad hoc (not from a bulk tool run), add it directly:

```bash
bb_add_recon(program_id=1, category="subdomain", value="admin.example.com", source="subfinder")
bb_add_recon(program_id=1, category="endpoint", value="https://api.example.com/v2/users", source="waybackurls")
bb_add_recon(program_id=1, category="technology", value="React 18", source="whatweb")
```

This keeps recon data organized, searchable, and separate from findings.

### B. One Observation Per Major Recon Phase (optional)

For a narrative summary of what was discovered, use an observation (not a
finding — recon is informational, not a vulnerability):

```json
bb_log_observation({
  "program_id": 1,
  "title": "Recon: example.com — Attack Surface Summary",
  "summary": "## Subdomains Found\n<list>\n\n## Live Hosts\n<list>\n\n## Technologies\n<list>\n\n## Interesting Endpoints\n<list>\n\n## Auth Surface\n<list>",
  "category": "recon",
  "confidence": "high",
  "agent": "<your-agent>"
})
```

Attach recon files to the observation:
```
bb_upload_attachment(id=<observation_id>, file_path="./subs.txt")
```

**Why use observations instead of findings for recon?**
- Recon is not a vulnerability — using a finding pollutes the findings list
- Observations can be closed (→ `closed`) when the target is done
- The program brief (`bb_get_program_brief`) shows open observations,
  keeping recon visible without cluttering main findings

---

## Agent Workspace Navigation (grep-first, never bulk-read)

The recon pipeline (`bb recon start`, see `documentations/system/20-recon-engine.md`)
maintains six cumulative, deduped JSONL mirrors under `programs/<slug>/recon/` so an
agent can query fresh attack-surface data without an MCP round-trip. These grow large
fast — never `Read`/`cat` a whole file into context. Use `grep`/`rg`/`jq`/`head`/`tail`,
applying `.opencode/rules/dynamic-prompts.md`'s "smallest high-signal token set" rule to
this specific data:

| File | One row per | Key fields |
|------|-------------|------------|
| `discovery/subdomains.jsonl` | discovered subdomain | `value`, `source` |
| `liveness/live_hosts.jsonl` | live (httpx-probed) host | `identifier`, `status_code`, `title`, `technologies` |
| `historical/urls.jsonl` | historical URL (katana/gau/wayback) | `identifier`, `path`, `protocol` |
| `js_miner/endpoints.jsonl` | endpoint candidate mined from JS | `bundle_url`, `path` |
| `js_miner/secrets.jsonl` | secret candidate mined from JS | `bundle_url`, `pattern`, `excerpt_redacted` |
| `misconfigs/cloud_assets.jsonl` | nuclei config-exposure hit | `template-id`, `host` |

### Common queries

```bash
# count rows per file first — cheap sanity check before touching anything
wc -l programs/<slug>/recon/*/*.jsonl

# live hosts only, 2xx/3xx (triage dead/blocked ones separately, see below)
jq -c 'select(.status_code < 400)' programs/<slug>/recon/liveness/live_hosts.jsonl

# API-shaped endpoints mined from JS bundles
jq -c 'select(.path | startswith("/api"))' programs/<slug>/recon/js_miner/endpoints.jsonl

# historical URLs with a redirect/SSRF-shaped param
rg '[?&](url|redirect)=' programs/<slug>/recon/historical/urls.jsonl

# newest N rows without reading the whole file
tail -n 20 programs/<slug>/recon/discovery/subdomains.jsonl

# secrets found so far — never paste raw values into chat/portal (evidence
# hygiene, .opencode/rules/reporting.md)
jq -c '{bundle_url, pattern}' programs/<slug>/recon/js_miner/secrets.jsonl
```

`RECON_INDEX.generated.md` in the same directory is the Graphify-queryable Markdown
mirror of all six files (one `##` heading per file, one `###` per unique
host/URL/bundle). Prefer `bb recon query "<question>" --program <id>` (wraps
`graphify query` against that program's own recon graph) over grepping the index by
hand once you have a specific question.

### Smart Tips — read before guessing a next step

`bb_get_program_brief`'s `recommended_next_actions` field — also mirrored to
`programs/<slug>/recon/NEXT_ACTIONS.generated.md` (`cat`-able with no MCP round-trip,
see `.claude/agent-memory/lead-orchestrator/feedback_agent_file_interface.md`) — is a
short, deterministic list of `{category, source, matches, tip}` objects generated by
`app/pipelines/recon/tips.py` from the same six files: content-discovery, SSRF/open-redirect,
exposed-secret, and cloud-misconfig leads. Each `tip` is already gated against the
program's `prohibited_testing_methods` policy (it never names a prohibited automated
tool — it rewords to a manual equivalent instead). Read this list at session start and
after every pipeline run that materializes new data; it is cheaper and more current
than re-deriving the same lead by hand from the raw JSONL, and it should drive what you
test next, not just inform it.

### Target prioritization

Work `liveness/live_hosts.jsonl` rows with a 2xx/3xx status and a real title/tech
fingerprint before generic `discovery/subdomains.jsonl` entries with no liveness data —
a live, fingerprinted host is a concrete asset; an unresolved subdomain name is not yet
attack surface. Within live hosts, prefer ones a Smart Tip already flagged over ones
found by manual browsing — the tip already narrowed six files down to one specific
lead. This is the same "what can the attacker do right now" filter as
`.opencode/rules/orchestration.md`'s impact test, applied one step earlier: prioritize
recon effort the way you'd prioritize a finding's impact.

### 403/429/rate-limit handling

Applies `.opencode/rules/scriptkid.md`'s tool-first/scope discipline to this specific
data: a `403`/`429` row in `liveness/live_hosts.jsonl` is a lead, not a dead end and not
license to hammer it. Note it, and verify manually with one or two non-destructive
requests before deciding it's genuinely blocked vs. worth a lower-intensity manual
probe. The misconfig stage already runs nuclei as a single rate-limited pass
(`-c 15 -rl 100`, one pass per run — see `documentations/system/20-recon-engine.md`
"Known operational constraints"); never re-run a scanner at higher intensity to push
past a 429 — start a fresh pipeline run only if genuinely needed.

---

## Recon Red Flags → Immediate Action

When you see these in recon output, stop and test immediately:

| Signal | Action |
|--------|--------|
| `staging.`, `dev.`, `test.` subdomain | Check for relaxed security, debug endpoints |
| `admin.`, `dashboard.`, `internal.` | Check for exposed admin without auth |
| `api.` with swagger/openapi docs | Load docs, enumerate all endpoints |
| Port 8080/8443 open | Often dev server with no auth |
| `X-Powered-By: PHP/5.x` | Old version, check for known CVEs |
| `.git`, `.env`, `.DS_Store` accessible | Source code / credential exposure |
| AWS S3 bucket in subdomains | Check for public access / takeover |
| GitHub repos with company name | Code recon for secrets and endpoints |
| `debug=true` accepted | May expose stack traces, internal paths |

---

## Tools Quick Reference

| Tool | Purpose | Install |
|------|---------|---------|
| subfinder | Subdomain enumeration | `go install github.com/projectdiscovery/subfinder/v2/cmd/subfinder@latest` |
| amass | Subdomain + ASN enumeration | `go install github.com/owasp-amass/amass/v4/...@master` |
| httpx | HTTP probing | `go install github.com/projectdiscovery/httpx/cmd/httpx@latest` |
| ffuf | Directory/parameter fuzzing | `go install github.com/ffuf/ffuf/v2@latest` |
| nuclei | Template-based scanning | `go install github.com/projectdiscovery/nuclei/v3/cmd/nuclei@latest` |
| gau | Historical URLs | `go install github.com/lc/gau/v2/cmd/gau@latest` |
| waybackurls | Wayback Machine URLs | `go install github.com/tomnomnom/waybackurls@latest` |
| arjun | Parameter discovery | `pip install arjun` |
| getJS | JavaScript file discovery | `npm i -g getjs` |
| trufflehog | Secret scanning | `brew install trufflehog` |
| interactsh | OOB interaction server | `go install github.com/projectdiscovery/interactsh/cmd/interactsh-client@latest` |
