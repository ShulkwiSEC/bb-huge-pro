# Evidence Collection for Bug Bounty Reports

Source: intel-opencode (MIT) — adapted for bug bounty context.
Why: Our report-writing skill tells WHAT to include, not HOW TO COLLECT and PACKAGE evidence properly.

## Why Evidence Quality Matters

- Triagers reject reports with "200 OK" but no actual data
- Screenshots without context are meaningless
- Missing request/response pairs make reproduction impossible
- Poor evidence = delayed triage = delayed payout

## What to Collect (Per Finding)

### Minimum Evidence Set
1. **Exact HTTP request** (method, URL, headers, body)
2. **Exact HTTP response** (status, headers, body showing impact)
3. **PoC script** (reproducible, env-var driven)
4. **Screenshot** (annotated, showing the impact)
5. **Context** (which account, what state, what prerequisites)

### For Each Evidence Item
- Timestamp when collected
- Tool used to collect (Burp, curl, browser)
- Account/identity used
- Any modifications made (token redaction, etc.)

## Collection Tools

### Burp Suite
- right-click → Copy as curl command
- right-click → Save item (raw request/response)
- Proxy → HTTP history → right-click → Save selected items
- Extensions → Collaborator → copy interaction

### Browser DevTools
- Network tab → right-click → Copy → Copy as cURL
- Network tab → right-click → Save all as HAR
- Console → copy error messages

### Command Line
```bash
# Save full request/response
curl -v -o response.txt -D headers.txt https://target.com/api/vuln

# With Burp proxy
curl -x http://127.0.0.1:8080 -k https://target.com/api/vuln

# Save HAR from httpx
httpx -u https://target.com -json -o evidence.json
```

## Screenshot Best Practices

### What to Show
- Browser URL bar (showing the endpoint)
- Response body (showing the data/impact)
- Annotate with arrows/circles on key areas
- Include timestamp if relevant

### What to Hide
- Browser bookmarks bar (identity fingerprint)
- Extension icons (identity fingerprint)
- Other tabs (may leak context)
- Personal email/name in UI

### Tools
- Built-in OS screenshot (Snipping Tool, Cmd+Shift+4)
- Flameshot (Linux) — annotation built-in
- ShareX (Windows) — annotation + upload

## Request/Response Packaging

### Raw Format (Preferred by Triagers)
```
POST /api/v1/users/123 HTTP/1.1
Host: target.com
Authorization: Bearer ATTACKER_TOKEN
Content-Type: application/json

{"role": "admin"}

HTTP/1.1 200 OK
Content-Type: application/json

{"id": 123, "role": "admin", "email": "victim@test.com"}
```

### Curl Format (Copy-Paste Ready)
```bash
curl -X POST https://target.com/api/v1/users/123 \
  -H "Authorization: Bearer ATTACKER_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"role": "admin"}'
```

### HAR Format (Full Session)
- Export from browser DevTools → Network → Save all as HAR
- Redact cookies/tokens before attaching
- Large but complete — good for complex flows

## PoC Script Standards

### Structure
```python
#!/usr/bin/env python3
"""PoC: [finding title]"""
import requests
import sys
import os

TARGET = os.environ.get("TARGET", "https://target.com")
TOKEN = os.environ.get("ATTACKER_TOKEN", "")

def poc():
    # Step 1: setup
    # Step 2: exploit
    # Step 3: verify
    # Step 4: print results
    pass

if __name__ == "__main__":
    sys.exit(0 if poc() else 1)
```

### Requirements
- Reads config from env vars (never hardcoded)
- Prints each step
- Asserts the vulnerable condition
- Exit 0 = reproduced, exit 1 = failed
- No exotic dependencies (requests + stdlib only)

## Evidence Hygiene

### Redaction Rules
- Replace real tokens with `ATTACKER_TOKEN_HERE`
- Replace real emails with `attacker@test.com`, `victim@test.com`
- Replace real names with `Attacker User`, `Victim User`
- Keep URL paths, parameters, and response structure intact
- Never redact the actual vulnerability (that's the proof)

### Storage
- Save to `programs/<slug>/findings/<id>/` directory
- Name files descriptively: `request.txt`, `response.txt`, `poc.py`, `screenshot.png`
- Keep original unredacted copies locally (never submit)

### Chain of Custody
- Record when each piece of evidence was collected
- Record which tool collected it
- Record any modifications made
- This matters if the finding is disputed

## Common Evidence Mistakes

| Mistake | Why It's Bad | Fix |
|---------|-------------|-----|
| Only showing "200 OK" | Doesn't prove impact | Show the actual data in response |
| No request in report | Can't reproduce | Always include full HTTP request |
| Screenshot without URL bar | Can't verify endpoint | Always show URL bar |
| Hardcoded tokens in PoC | Credential exposure | Use env vars |
| Missing prerequisites | Can't reproduce | Document account state, cookies needed |
| Redacting the vuln | No proof of impact | Only redact credentials, not the bug |
