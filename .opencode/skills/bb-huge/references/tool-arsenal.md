# Tool Arsenal — run tools first, verify by hand

The concrete, installed bug-bounty toolset on this box + exact invocations. Every hunting
agent loads this and **drives these tools for breadth/repetition**, then manually verifies and
proves impact. Prefer the installed toolchain over reimplementing scanner/fuzzer behavior by hand
when it's installed.

## Rules (non-negotiable)
1. **Scope + policy first.** Only run against assets in the active program's scope; respect
   rate-limits and prohibited actions. Fingerprint before choosing a tool.
2. **Reuse, don't reinvent.** `command -v <tool>` first. If missing, install it (snippets below),
   record the install in `memory/tools/<tool>.md`.
3. **Lowest useful intensity first.** Start with small/targeted wordlists and low rate; escalate
   only if the target tolerates it. Never DoS.
4. **Save machine-readable output.** `OUT=recon/<target>/<tool>_$(date +%Y%m%d_%H%M%S).<ext>`;
   prefer `-json`/`-o`. Keep raw output next to parsed notes.
5. **Scanner output is a lead, never a finding.** Manually reproduce every candidate and prove impact.
6. Grow `memory/tools/<tool>.md` when a run yields a reusable invocation, caveat, or false-positive
   pattern (see `memory/tools/wpscan.md` for the shape). Then `memory/rebuild.sh`.
7. **Close the proof.** After confirming a primitive, load `post-exploitation.md` and execute its
   class-specific safe proof before handoff; otherwise keep the result as an observation.

## Wordlists (installed)
- SecLists: `/usr/share/seclists/` (also `/usr/share/wordlists/seclists`)
- Common dirs: `/usr/share/seclists/Discovery/Web-Content/{common.txt,raft-medium-directories.txt,raft-medium-files.txt}`
- API: `/usr/share/seclists/Discovery/Web-Content/api/{api-endpoints.txt,objects.txt}`
- Params: `/usr/share/seclists/Discovery/Web-Content/burp-parameter-names.txt`
- Subdomains: `/usr/share/seclists/Discovery/DNS/{subdomains-top1million-110000.txt,bitquark-subdomains-top100000.txt}`
- Passwords: `/usr/share/wordlists/rockyou.txt.gz` (gunzip first)

## Installed (this box)
`ffuf gobuster dirb dirbuster feroxbuster wfuzz nuclei sqlmap wpscan nikto nmap masscan naabu
subfinder amass "$HOME/.go/bin/httpx" katana gau waybackurls hydra medusa john hashcat msfconsole whatweb curl jq`

Use `"$HOME/.go/bin/httpx"` for ProjectDiscovery httpx on this host. Bare
`httpx` resolves to `/usr/bin/httpx`, the unrelated Python HTTP client.

## Vendored in-repo (always available)
- **firevault_keycheck** — Google/Firebase `AIza...` key attack battery A–M (project
  identification, RTDB read/write, anonymous/email signup + idToken escalation,
  Firestore, sendOobCode, IdP probe, Remote Config, Gemini, TTS). Derived from FireVault.
  ```bash
  python3 .opencode/skills/google-api-key-abuse/scripts/firevault_keycheck.py -k AIza... \
      --rtdb-url https://<p>-default-rtdb.firebaseio.com --app-id 1:<num>:android:<hash> \
      --out $OUT_FIREVAULT.json
  ```
  Output is a lead, not a finding — manually reproduce each `success: true` with a raw
  request/response pair. Methodology: `.opencode/skills/google-api-key-abuse/`, playbook
  `playbooks/google-api-key-assessment.md`.

## Install-if-missing (record in memory/tools/)
```bash
# ProjectDiscovery + tomnomnom (Go)
go install github.com/projectdiscovery/dnsx/cmd/dnsx@latest
go install github.com/projectdiscovery/interactsh/cmd/interactsh-client@latest   # OOB/SSRF/blind
go install github.com/tomnomnom/{assetfinder,anew,qsreplace,unfurl,gf,waybackurls}@latest
go install github.com/hahwul/dalfox/v2@latest                                    # XSS
go install github.com/sensepost/gowitness@latest                                 # screenshots
# pipx (Python)
pipx install arjun            # param discovery
pipx install trufflehog3      # secrets   (or: go install github.com/trufflesecurity/trufflehog@latest)
pipx install ghauri           # SQLi (sqlmap alt)
git clone https://github.com/ticarpi/jwt_tool ~/tools/jwt_tool   # JWT
```

## By phase / vuln class

### Recon & attack surface  (→ recon-agent, js-recon-hunter, exposure-hunter)
```bash
subfinder -d $T -all -silent | anew $OUT/subs.txt
amass enum -passive -d $T | anew $OUT/subs.txt
dnsx -l $OUT/subs.txt -silent -a -resp | tee $OUT/resolved.txt
"$HOME/.go/bin/httpx" -l $OUT/subs.txt -silent -sc -title -tech-detect -json -o $OUT/httpx.json
naabu -host $T -top-ports 1000 -silent            # ports (respect scope)
katana -u https://$T -d 3 -jc -kf all -silent | anew $OUT/urls.txt
gau --subs $T | anew $OUT/urls.txt ; echo $T | waybackurls | anew $OUT/urls.txt
gf xss|ssrf|sqli|idor|redirect < $OUT/urls.txt    # classify (needs tomnomnom/gf patterns)
nuclei -l $OUT/httpx.json -severity critical,high,medium -o $OUT/nuclei.txt   # ONE pass, no rerun escalation
```

### Content / endpoint / param discovery  (all hunters)
```bash
ffuf -u https://$T/FUZZ -w /usr/share/seclists/Discovery/Web-Content/raft-medium-directories.txt \
  -mc 200,204,301,302,307,401,403 -rate 50 -t 40 -timeout 10 -json -o $OUT/ffuf_dirs.json
feroxbuster -u https://$T -w /usr/share/seclists/Discovery/Web-Content/raft-medium-directories.txt \
  --rate-limit 50 --timeout 10 -o $OUT/ferox.txt          # recursive
gobuster dir -u https://$T -w .../common.txt -t 20 -o $OUT/gobuster.txt
arjun -u https://$T/endpoint -oJ $OUT/arjun.json           # hidden params
ffuf -u https://$T/api?FUZZ=x -w .../burp-parameter-names.txt -fs 0 -rate 50   # param fuzz
```

### Injection  (→ injection-hunter)
```bash
sqlmap -u "https://$T/p?id=1" --batch --level 2 --risk 1 --random-agent --output-dir=$OUT/sqlmap   # start low
sqlmap -r request.txt --batch --dbs         # from a saved Burp request; NEVER --dump full tables for PoC
ghauri -u "https://$T/p?id=1" --batch        # alt engine
# SSTI/cmdi: manual probes ({{7*7}}, ;id) + interactsh-client for blind OOB
nuclei -u https://$T -tags sqli,ssti,rce,xxe -o $OUT/nuclei_inj.txt
```

### XSS  (→ xss-hunter)
```bash
dalfox url https://$T/search?q=FUZZ --waf-evasion -o $OUT/dalfox.txt
gf xss < $OUT/urls.txt | qsreplace '"><svg onload=confirm(1)>' | "$HOME/.go/bin/httpx" -silent -mc 200  # candidates
# ALWAYS confirm execution in a real browser (browser_navigate → browser_snapshot), not just reflection
```

### CMS / tech-specific  (all)
```bash
whatweb https://$T ; nuclei -u https://$T -tags tech,cve
wpscan --url https://$T --enumerate vp,vt,u --api-token $WPSCAN_API -o $OUT/wpscan.txt   # WordPress → see memory/tools/wpscan.md
nikto -h https://$T -o $OUT/nikto.txt -Format txt           # noisy; scoped use
```

### Auth / JWT / brute  (→ auth-hunter)
```bash
python3 ~/tools/jwt_tool/jwt_tool.py <JWT> -M at              # all attacks (alg confusion, null sig)
python3 ~/tools/jwt_tool/jwt_tool.py <JWT> -C -d /usr/share/wordlists/rockyou.txt  # crack weak HMAC (bounded)
hashcat -m 16500 jwt.txt rockyou.txt                          # offline JWT crack
# hydra/medusa: ONLY on your own account/lab and within rate policy — never lock out real users
```

### SSRF / blind / OOB  (→ ssrf-hunter, injection-hunter)
```bash
interactsh-client -v           # get a unique OOB domain; use it as the payload target, watch for hits
```

### Secrets / exposure  (→ exposure-hunter, js-recon-hunter)
```bash
trufflehog git https://github.com/<org>/<repo> --only-verified
trufflehog filesystem $OUT/js/ --only-verified     # after downloading JS bundles
gitleaks detect -s <repo> -r $OUT/gitleaks.json
# JS: fetch bundles, grep for keys/endpoints
katana -u https://$T -jc -silent | grep '\.js$' | while read u; do curl -s "$u"; done > $OUT/js/all.js
grep -REion "(api[_-]?key|secret|token|aws_access|bearer)[\"'=: ]" $OUT/js/
```

### Screenshots / triage  (→ recon-agent)
```bash
gowitness scan file -f $OUT/httpx.txt --screenshot-path $OUT/shots/    # or: eyewitness
```
