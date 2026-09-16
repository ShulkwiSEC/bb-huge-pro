---
name: cmdi-command-injection
description: >-
  Command injection playbook. Use when user input may reach shell commands, process execution, converters, import pipelines, or blind out-of-band command sinks.
---

# SKILL: OS Command Injection — Expert Attack Playbook

> **AI LOAD INSTRUCTION**: Expert command injection techniques. Covers all shell metacharacters, blind injection, time-based detection, OOB exfiltration, polyglot payloads, and real-world code patterns. Base models miss subtle injection through unexpected input vectors.

## 0. RELATED ROUTING

Before going deep, you can first load:

- upload insecure files when the shell sink is part of a broader upload, import, or conversion workflow

---

## Common Injection Entry Points

| Entry | Example |
|---|---|
| Network tools | ping, nslookup, traceroute, whois forms |
| File conversion | image resize, PDF generate, format convert |
| Email senders | From address, name fields in notification emails |
| Search/sort parameters | Passed to grep, find, sort commands |
| Log viewing | Passed to tail, grep commands |
| Custom script execution | "Run test" features, CI/CD hooks |
| DNS lookup features | rDNS lookup, WHOIS query |
| Backup/restore features | File path parameters |
| Archive processing | zip/unzip, tar with user-provided filename |

---

## Blind Injection Decision Tree

```
Found potential injection point?
├── Try basic: ; sleep 5
│   └── Response delays? → Confirmed blind injection
│       ├── Extract data via timing: if/then sleep
│       └── Use OOB: curl/nslookup to Collaborator
│
├── No delay observed?
│   ├── Try: | sleep 5
│   ├── Try: $(sleep 5)
│   ├── Try: ` sleep 5 `
│   ├── Try after URL encoding: %3B%20sleep%205
│   └── Try double encoding: %253B%2520sleep%25205
│
└── All blocked → check WEB APPLICATION LAYER
    Filter on input? → encode differently
    Filter on specific commands? → whitespace bypass, $IFS, glob
```

---

## On-Demand Sub-Skills

| Sub-skill | When to load |
|-----------|-------------|
| `core/payloads.md` | Shell metacharacters, vulnerable code patterns (PHP/Python/Node/Perl/ASP), blind injection detection (time-based, OOB DNS/HTTP/file), injection context variations, payload library (info gathering, reverse shells), basic filter bypass (space/slash alternatives, keyword bypass, newline injection) |
| `core/advanced.md` | Advanced WAF bypass (wildcard expansion, cat alternatives, comment insertion, XOR/base64/chr assembly, dollar-sign tricks), PHP disable_functions bypass paths (LD_PRELOAD, Shellshock, Apache mod_cgi, PHP-FPM, COM Object, ImageMagick delegate), component-level injection (ImageMagick, FFmpeg, Elasticsearch Groovy, ping/traceroute), Windows cmd.exe vs PowerShell injection matrix, container/K8s exec injection, environment variable injection |

---

## Rules

- Always test all metacharacter families — semicolon, pipe, ampersand, backtick, dollar-paren
- Start with blind detection (time-based) before attempting OOB
- Test both Linux and Windows payloads if OS is unknown
- Log every injection attempt and result — even failures narrow the filter rules
- When WAF blocks, try encoding variants (URL, double, Unicode) before giving up
- For RCE confirmation: run `id` or `whoami` — do not stop at blind time delay
- Test both with and without URL encoding
- Save confirmed PoCs with `http(action="save_poc", ...)`
- Mermaid syntax rules: `flowchart TD`, quote labels, no em-dashes, short alphanumeric node IDs
