---
name: recon-tool-availability
description: which recon pipeline tools are actually installed in this environment vs need substitution, and the httpx name collision gotcha
metadata:
  type: reference
---

Checked on 2026-08-30. Installed and on PATH: `subfinder`, `katana`, `gau`,
`waybackurls`, `nuclei` (all under `~/.go/bin/`), `jq`. **Not installed**:
`assetfinder`, `dnsx`, `gf`, `anew`, `pdtm`. No `CHAOS_API_KEY` set (subfinder
Chaos source config is empty).

**httpx name collision — the important one.** `/usr/bin/httpx` on PATH is the
Python `httpx` HTTP client CLI (`pip show httpx` → encode/httpx), not
ProjectDiscovery's httpx. The real PD httpx binary is at `~/.go/bin/httpx` but
loses PATH precedence to `/usr/bin/httpx`. Always invoke it by full path
(`~/.go/bin/httpx -l targets.txt -silent -status-code -title -tech-detect ...`)
or the recon pipeline silently no-ops / errors on `--version`/`-h`.

**Why:** Wasted a step confirming `httpx --version` failed with an unrelated
"No such option" error before realizing it was the wrong binary entirely.

**How to apply / substitutions used successfully:**
- No `dnsx` → skip the separate resolve step; PD `httpx -l hosts.txt` already
  does its own DNS resolution as part of probing and silently drops
  unresolvable hosts, so `subfinder → httpx` (skipping dnsx) still yields a
  clean live-hosts list.
- No `assetfinder` → subfinder alone, optionally + `crt.sh` JSON API
  (`curl -s "https://crt.sh/?q=%25.<domain>&output=json"`) as a second passive
  source. Note crt.sh is flaky/rate-limited from this host — treat a timeout
  as "no data", not a target-side signal, and don't block the pipeline on it.
- No `gf` → hand-rolled `grep -E` patterns for the classify step (idor/ssrf/
  xss/sqli candidates) work fine on the `urls.txt` output.
- No `anew` → `sort -u` merges/dedupes fine for one-shot recon runs; only
  matters for anew's specific "append-only against existing file" incremental
  behavior, which a plain `cat old new | sort -u > tmp && mv` reproduces.
- Nuclei templates directory is at `~/.local/nuclei-templates/` in this
  environment, not `~/nuclei-templates/` as in generic examples.
