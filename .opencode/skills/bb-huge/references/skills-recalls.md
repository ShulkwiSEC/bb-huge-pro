---
name: bb-huge-skills-recalls
description: >-
  Skill routing map for bb-huge. Maps every vuln/task class to the ranked
  skills that cover it. Load this alongside bb-huge to know which deep skills
  to load for the current situation. Updated by bb-skill-master after sessions.
version: auto
---

# bb-huge Skills Recalls

> **How to use:** Identify your current task class below.
> Load the listed skills with `"""Load skill \`<name>\`"""` at the start of your work.
> Load all listed for broad coverage; load top-2 for speed.
> bb-skill-master updates this file after each session.

## Recon & Surface Mapping

| Priority | Skill | Description |
|---|---|---|
| 1 | `web2-recon` | Web2 recon pipeline — subdomain enumeration (subfinder, Chaos API, assetfinder), live host… |
| 2 | `recon-for-sec` | Entry P1 category router for reconnaissance and methodology. Use when mapping scope, drawi… |
| 3 | `shodan-reconnaissance` | This skill should be used when the user asks to "search for exposed devices on the interne… |
| 4 | `red-team-tools` | This skill should be used when the user asks to "follow red team methodology", "perform bu… |
| 5 | `recon-scope-triage` | Triage ASM/recon output for ownership before testing — separate the target's real assets f… |
| 6 | `recon-and-methodology` | Reconnaissance and methodology playbook. Use when mapping assets, discovering endpoints, f… |
| 7 | `quickscan` | Run a quick security scan on a target. Consults the Brain first, validates scope, runs pas… |
| 8 | `pipeline` | Prepare the battlefield — recon, scanning, and surface ranking. Stops before hunting. Run … |
| 9 | `param-fuzz` | Systematic fuzzing across two dimensions: (1) content discovery — hidden directories, file… |
| 10 | `ethical-hacking-methodology` | This skill should be used when the user asks to "learn ethical hacking", "understand penet… |

## Authentication & Session

| Priority | Skill | Description |
|---|---|---|
| 1 | `authbypass-authentication-flaws` | Authentication bypass testing playbook. Use when assessing login flows, password reset log… |
| 2 | `account-takeover` | Advanced account takeover (ATO) testing methodology for bug bounty and application securit… |
| 3 | `auth-sec` | Entry P1 category router for authentication and authorization. Use when testing login flow… |
| 4 | `openid-sso` | Advanced OpenID, OIDC, SAML, and SSO security testing methodology for bug bounty and appli… |
| 5 | `oauth-flow-exploitation` | Identify and exploit logical flaws in OAuth 2.0 and OpenID Connect workflows. Use this ski… |
| 6 | `hunt-session` | Hunt Session Management vulnerabilities — session fixation (no regeneration on login), ins… |
| 7 | `hunt-forgot-password` | Hunt Forgot Password / Account Recovery Authentication Flaws — 5 distinct patterns: (1) us… |
| 8 | `email-testing` | End-to-end testing of email-dependent flows — signup confirmation, password reset, magic-l… |
| 9 | `broken-authentication` | This skill should be used when the user asks to "test for broken authentication vulnerabil… |
| 10 | `jwt-oauth-token-attacks` | JWT and OAuth token attack playbook. Use when validating token trust, signing algorithms, … |

## Authorization & Access Control (IDOR/BOLA/BFLA)

| Priority | Skill | Description |
|---|---|---|
| 1 | `idor-broken-object-authorization` | IDOR and broken object authorization testing playbook. Use when requests expose object ide… |
| 2 | `idor` | Advanced IDOR/BOLA testing methodology for bug bounty and application security work. Use w… |
| 3 | `authorization-bypass` | Advanced authorization bypass and privilege escalation testing methodology for bug bounty … |
| 4 | `timeline-builder` | Generate beautiful interactive timeline HTML pages from JSON data, with vertical, horizont… |
| 5 | `graphql-idor-via-introspection-leak` | Covers object-level authorization bypass in GraphQL APIs where introspection reveals hidde… |
| 6 | `api-security` | Deep API security assessment beyond surface scanning. Covers the full OWASP API Security T… |
| 7 | `api-authorization-and-bola` | API authorization and BOLA testing playbook. Use when APIs expose object identifiers, nest… |
| 8 | `windows-privilege-escalation` | Windows local privilege escalation playbook. Use when you have low-privilege shell access … |
| 9 | `web3-audit` | Smart contract security audit — 10 DeFi bug classes (accounting desync, access control, in… |
| 10 | `symmetric-cipher-attacks` | Symmetric cipher attack playbook. Use when exploiting block cipher mode weaknesses (CBC pa… |

## XSS & Browser Execution

| Priority | Skill | Description |
|---|---|---|
| 1 | `dom-based-xss` | Exploit Document Object Model (DOM) Based Cross-Site Scripting (XSS) vulnerabilities. Unli… |
| 2 | `browser-poc` | Use whenever a report needs a browser/UI-driven exploit demonstration (DOM XSS, a multi-st… |
| 3 | `xss-html-injection` | This skill should be used when the user asks to "test for XSS vulnerabilities", "perform c… |
| 4 | `xss-cross-site-scripting` | XSS playbook. Use when user-controlled content reaches HTML, attributes, JavaScript, DOM s… |
| 5 | `dangling-markup-injection` | Dangling markup injection playbook. Use when HTML injection is possible but JavaScript exe… |
| 6 | `csp-bypass-advanced` | Advanced Content Security Policy bypass techniques. Use when XSS or data exfiltration is b… |
| 7 | `clickjacking` | Clickjacking playbook. Use when testing whether target pages can be framed, whether X-Fram… |
| 8 | `xss` | Complete PortSwigger deep-dive with exact payloads for every lab variant including zero-da… |
| 9 | `waf-bypass-techniques` | WAF bypass methodology and generic evasion techniques. Use when a web application firewall… |
| 10 | `secure-code-review` | Systematically reviews code for SQL injection, XSS, SSRF, broken access control, cryptogra… |

## SQL & NoSQL Injection

| Priority | Skill | Description |
|---|---|---|
| 1 | `sqlmap-database-pentesting` | This skill should be used when the user asks to "automate SQL injection testing," "enumera… |
| 2 | `sqli` | Advanced SQL injection testing methodology for bug bounty and application security work. U… |
| 3 | `sql-injection-testing` | This skill should be used when the user asks to "test for SQL injection vulnerabilities", … |
| 4 | `injection-checking` | Entry P1 category router for injection testing. Use when routing between XSS, SQLi, SSRF, … |
| 5 | `database-scout` | Explore SQLite and PostgreSQL databases: list tables, inspect schemas (columns/types/const… |
| 6 | `waf-bypass-techniques` | WAF bypass methodology and generic evasion techniques. Use when a web application firewall… |
| 7 | `sqli-sql-injection` | SQL injection playbook. Use when input reaches SQL queries, authentication logic, sorting,… |
| 8 | `sql-insight` | Translate natural language to SQL, optimize query performance, and interpret EXPLAIN plans… |
| 9 | `nosql-injection` | NoSQL injection playbook. Use when MongoDB-style operators, JSON query objects, flexible s… |
| 10 | `database-testing` | Validate database integrity, test migrations forward and backward, verify schema constrain… |

## SSRF

| Priority | Skill | Description |
|---|---|---|
| 1 | `ssrf-server-side-request-forgery` | SSRF playbook. Use when the server fetches URLs, resolves hostnames, imports remote conten… |
| 2 | `dns-rebinding-attacks` | DNS rebinding attack playbook. Use when testing applications that trust DNS resolution for… |
| 3 | `ssrf-nextjs-server-actions` | Identify and exploit Server-Side Request Forgery (SSRF) vulnerabilities in Next.js  applic… |
| 4 | `ssrf` | Advanced SSRF testing methodology for bug bounty and application security work. Use when t… |
| 5 | `injection-checking` | Entry P1 category router for injection testing. Use when routing between XSS, SQLi, SSRF, … |
| 6 | `file-reading` | Advanced file read and path traversal testing methodology for bug bounty and application s… |

## Template Injection (SSTI / CSTI)

| Priority | Skill | Description |
|---|---|---|
| 1 | `server-side-template-injection` | Identify and exploit Server-Side Template Injection (SSTI) vulnerabilities within web appl… |
| 2 | `ssti-server-side-template-injection` | SSTI playbook. Use when template expressions, server-side rendering, preview features, or … |
| 3 | `ssti` | Advanced server-side template injection testing methodology for bug bounty and application… |
| 4 | `expression-language-injection` | Expression Language injection playbook. Use when Java EL, SpEL, OGNL, or MVEL expressions … |

## XXE & XML

| Priority | Skill | Description |
|---|---|---|
| 1 | `xxe-xml-external-entity` | XXE playbook. Use when XML, SVG, OOXML, SOAP, or parser-driven imports may resolve externa… |
| 2 | `xxe` | Advanced XML External Entity (XXE) testing methodology for bug bounty and application secu… |
| 3 | `xslt-injection` | XSLT injection testing: processor fingerprinting, XXE and document() SSRF, EXSLT write pri… |
| 4 | `saml-sso-assertion-attacks` | SAML SSO assertion attack playbook. Use when testing signature validation, assertion wrapp… |
| 5 | `hunt-xxe` | Hunting skill for xxe vulnerabilities. Built from 10 public bug bounty reports including S… |

## Command & Code Injection

| Priority | Skill | Description |
|---|---|---|
| 1 | `cmdi-command-injection` | Command injection playbook. Use when user input may reach shell commands, process executio… |
| 2 | `arbitrary-write-to-rce` | Arbitrary write to RCE playbook. Use when you have an arbitrary write primitive (from heap… |
| 3 | `xxe-xml-external-entity` | XXE playbook. Use when XML, SVG, OOXML, SOAP, or parser-driven imports may resolve externa… |
| 4 | `waf-bypass-techniques` | WAF bypass methodology and generic evasion techniques. Use when a web application firewall… |
| 5 | `vercel-react-best-practices` | React and Next.js performance optimization guidelines from Vercel Engineering. This skill … |
| 6 | `vercel-composition-patterns` | React composition patterns that scale. Use when refactoring components with boolean prop p… |
| 7 | `upload-insecure-files` | Insecure file upload playbook. Use when testing upload validation, storage paths, processi… |
| 8 | `subdomain-takeover` | Subdomain takeover detection and exploitation playbook. Use when targets have dangling CNA… |
| 9 | `ssh-penetration-testing` | This skill should be used when the user asks to "pentest SSH services", "enumerate SSH con… |
| 10 | `smtp-penetration-testing` | This skill should be used when the user asks to "perform SMTP penetration testing", "enume… |

## CSRF & CORS

| Priority | Skill | Description |
|---|---|---|
| 1 | `cors-misconfiguration-exploitation` | Identify and exploit Cross-Origin Resource Sharing (CORS) misconfigurations. Use this skil… |
| 2 | `cors-cross-origin-misconfiguration` | CORS misconfiguration testing playbook. Use when analyzing cross-origin trust, credentiale… |
| 3 | `clickjacking-ui-redressing` | Identify and exploit Clickjacking (UI Redressing) vulnerabilities where a malicious websit… |
| 4 | `browser-poc` | Use whenever a report needs a browser/UI-driven exploit demonstration (DOM XSS, a multi-st… |
| 5 | `auth-sec` | Entry P1 category router for authentication and authorization. Use when testing login flow… |
| 6 | `web-cache` | Advanced web cache poisoning and cache deception testing methodology for bug bounty and ap… |
| 7 | `dangling-markup-injection` | Dangling markup injection playbook. Use when HTML injection is possible but JavaScript exe… |
| 8 | `csrf-cross-site-request-forgery` | CSRF testing playbook. Use when reviewing state-changing web flows, anti-CSRF defenses, Sa… |
| 9 | `csrf` | Advanced CSRF testing methodology for bug bounty and application security work. Use when t… |
| 10 | `clickjacking` | Clickjacking playbook. Use when testing whether target pages can be framed, whether X-Fram… |

## File Upload & Path Traversal

| Priority | Skill | Description |
|---|---|---|
| 1 | `path-traversal-lfi` | Path traversal and LFI playbook. Use when file paths, download endpoints, include operatio… |
| 2 | `path-traversal` | Exploit path traversal and local/remote file inclusion (LFI/RFI) via URL parameters, cooki… |
| 3 | `file-path-traversal` | This skill should be used when the user asks to "test for directory traversal", "exploit p… |
| 4 | `file-upload` | Complete PortSwigger deep-dive with exact payloads for every lab variant including zero-da… |
| 5 | `file-reading` | Advanced file read and path traversal testing methodology for bug bounty and application s… |
| 6 | `file-access-vuln` | Entry P1 category router for file access and upload workflows. Use when testing download e… |
| 7 | `xss-cross-site-scripting` | XSS playbook. Use when user-controlled content reaches HTML, attributes, JavaScript, DOM s… |
| 8 | `upload-insecure-files` | Insecure file upload playbook. Use when testing upload validation, storage paths, processi… |
| 9 | `regression-modeler` | Run regression analysis (OLS or logistic) on uploaded CSV/Excel data, generating coefficie… |
| 10 | `rce` | Advanced remote code execution testing methodology for bug bounty and application security… |

## Request Smuggling & Cache Poisoning

| Priority | Skill | Description |
|---|---|---|
| 1 | `web-cache-deception` | Web cache deception and poisoning playbook. Use when CDN, reverse proxy, or application ca… |
| 2 | `web-cache` | Advanced web cache poisoning and cache deception testing methodology for bug bounty and ap… |
| 3 | `request-smuggling` | HTTP request smuggling and desynchronization testing. Use when front proxies, CDNs, or loa… |
| 4 | `http2-specific-attacks` | HTTP/2 protocol-specific attack playbook. Use when the target supports HTTP/2 and you need… |
| 5 | `heap-exploitation` | Heap exploitation playbook. Use when targeting ptmalloc2/glibc heap vulnerabilities includ… |
| 6 | `dos` | Advanced denial-of-service testing methodology for bug bounty and application security wor… |
| 7 | `caching` | Caching strategies — invalidation, TTL guidelines, cache keys, cache layers, and when not … |

## API Security & GraphQL

| Priority | Skill | Description |
|---|---|---|
| 1 | `route-to-openapi` | Generates RESTful API documentation (OpenAPI 3.0 / Swagger spec) by scanning route definit… |
| 2 | `api-fuzzing-bug-bounty` | This skill should be used when the user asks to "test API security", "fuzz APIs", "find ID… |
| 3 | `code-documenter` | Use when adding docstrings, creating API documentation, or building documentation sites. I… |
| 4 | `api-testing` | Test REST and GraphQL APIs with Playwright APIRequestContext, Supertest, or standalone HTT… |
| 5 | `api-security` | Deep API security assessment beyond surface scanning. Covers the full OWASP API Security T… |
| 6 | `api-recon-and-docs` | API reconnaissance and documentation review playbook. Use when discovering endpoints, sche… |
| 7 | `api-mass-assignment-exploitation` | Identify and exploit Mass Assignment vulnerabilities in APIs. Use this skill when testing … |
| 8 | `api-hacking` | Advanced API security testing methodology for bug bounty and application security work. Us… |
| 9 | `api-authorization-and-bola` | API authorization and BOLA testing playbook. Use when APIs expose object identifiers, nest… |
| 10 | `graphql-introspection-abuse` | Exploit exposed GraphQL introspection endpoints to map the entire API schema. This skill  … |

## Business Logic

| Priority | Skill | Description |
|---|---|---|
| 1 | `business-logic-vulnerabilities` | Business logic vulnerability playbook. Use when reasoning about workflows, race conditions… |
| 2 | `business-logic-vuln` | Entry P1 category router for business logic testing. Use when workflow abuse, race conditi… |
| 3 | `race-condition` | Race condition and TOCTOU testing for web apps. Use when testing one-time operations, conc… |
| 4 | `business-logic` | Application-level business logic security testing for any domain. Takes an understanding-f… |
| 5 | `where-was-this-taken` | End-to-end workflow to establish where and when a photo or video was captured and whether … |
| 6 | `sast` | Source code vulnerability hunting (SAST). Decomposes analysis into specialized passes: map… |
| 7 | `r2-upload` | Upload files to Cloudflare R2, AWS S3, or any S3-compatible storage (like MinIO) and gener… |
| 8 | `qa-do` | Route a plain-language QA situation to the next 1-2 skills, then carry out the requested w… |
| 9 | `payment-testing` | Test payment and checkout flows end to end against PSP sandboxes — Stripe first, with the … |
| 10 | `observability-driven-testing` | Use production telemetry as INPUT to design new tests. Covers OpenTelemetry integration wi… |

## Race Conditions

| Priority | Skill | Description |
|---|---|---|
| 1 | `race-condition` | Race condition and TOCTOU testing for web apps. Use when testing one-time operations, conc… |
| 2 | `sast` | Source code vulnerability hunting (SAST). Decomposes analysis into specialized passes: map… |
| 3 | `observability-driven-testing` | Use production telemetry as INPUT to design new tests. Covers OpenTelemetry integration wi… |
| 4 | `http-load-profiler` | Run stepped HTTP load tests with ab/wrk, ramping concurrency levels to collect p50/p90/p99… |
| 5 | `crash-analysis` | Crash triage and exploitability assessment for userspace binaries — WinDbg/GDB analysis, A… |
| 6 | `c-review` | Performs comprehensive C/C++ security review for memory corruption, integer overflows, rac… |
| 7 | `business-logic-vuln` | Entry P1 category router for business logic testing. Use when workflow abuse, race conditi… |
| 8 | `anti-debugging-techniques` | Anti-debugging detection and bypass playbook. Use when reversing protected binaries that d… |

## Cryptography Weaknesses

| Priority | Skill | Description |
|---|---|---|
| 1 | `wycheproof` | Validates cryptographic implementations against Project Wycheproof's test vectors, which e… |
| 2 | `lattice-crypto-attacks` | Lattice-based cryptanalysis playbook. Use when attacking RSA via Coppersmith small roots, … |
| 3 | `jwt-algorithm-confusion` | Identify and exploit Algorithm Confusion vulnerabilities in JSON Web Tokens (JWT). This sk… |
| 4 | `crypto-review` | Review mobile app cryptographic implementations against MASVS-CRYPTO controls and MASTG te… |
| 5 | `constant-time-testing` | Measures timing side channels in cryptographic implementations by running them, using dude… |
| 6 | `symmetric-cipher-attacks` | Symmetric cipher attack playbook. Use when exploiting block cipher mode weaknesses (CBC pa… |
| 7 | `secure-code-review` | Systematically reviews code for SQL injection, XSS, SSRF, broken access control, cryptogra… |
| 8 | `windows-lateral-movement` | Windows lateral movement playbook. Use when pivoting between Windows hosts via PsExec, WMI… |
| 9 | `type-juggling` | PHP type juggling and weak comparison (`==`) bypass. Use when authentication, HMAC/signatu… |
| 10 | `rsa-attack-techniques` | RSA attack playbook for CTF and real-world cryptanalysis. Use when given RSA parameters (n… |

## OAuth / OIDC / SSO

| Priority | Skill | Description |
|---|---|---|
| 1 | `oauth-flow-exploitation` | Identify and exploit logical flaws in OAuth 2.0 and OpenID Connect workflows. Use this ski… |
| 2 | `openid-sso` | Advanced OpenID, OIDC, SAML, and SSO security testing methodology for bug bounty and appli… |
| 3 | `oauth-oidc-misconfiguration` | OAuth and OIDC misconfiguration testing playbook. Use when reviewing redirect URI handling… |
| 4 | `account-takeover` | Advanced account takeover (ATO) testing methodology for bug bounty and application securit… |
| 5 | `xxe` | Advanced XML External Entity (XXE) testing methodology for bug bounty and application secu… |
| 6 | `saml-sso-assertion-attacks` | SAML SSO assertion attack playbook. Use when testing signature validation, assertion wrapp… |
| 7 | `jwt-oauth-token-attacks` | JWT and OAuth token attack playbook. Use when validating token trust, signing algorithms, … |
| 8 | `auth-sec` | Entry P1 category router for authentication and authorization. Use when testing login flow… |
| 9 | `oauth` | Advanced OAuth security testing methodology for bug bounty and application security work. … |
| 10 | `csrf-cross-site-request-forgery` | CSRF testing playbook. Use when reviewing state-changing web flows, anti-CSRF defenses, Sa… |

## Mobile (Android / iOS)

| Priority | Skill | Description |
|---|---|---|
| 1 | `offensive-mobile` | Mobile (Android + iOS) application penetration testing methodology. Covers static analysis… |
| 2 | `mobile-ssl-pinning-bypass` | Mobile SSL pinning bypass playbook. Use when intercepting HTTPS traffic from mobile applic… |
| 3 | `mobile-threat-model` | Create a comprehensive threat model for a mobile application using STRIDE methodology mapp… |
| 4 | `mobile-security` | Advanced mobile application security testing methodology for bug bounty and application se… |
| 5 | `secure-storage-audit` | Audit mobile app source code for insecure data storage vulnerabilities per MASVS-STORAGE c… |
| 6 | `secure-mobile-dev-guide` | Provide secure mobile development guidance based on the NowSecure Secure Mobile Developmen… |
| 7 | `resilience-assessment` | Assess mobile app resilience against reverse engineering and tampering per MASVS-RESILIENC… |
| 8 | `privacy-audit` | Audit mobile app privacy practices against MASVS-PRIVACY controls and MASTG tests. Use whe… |
| 9 | `platform-interaction-review` | Review mobile app platform interaction security against MASVS-PLATFORM controls and MASTG … |
| 10 | `network-security-check` | Check mobile app network communication security against MASVS-NETWORK controls and MASTG t… |

## Cloud & Container Escape

| Priority | Skill | Description |
|---|---|---|
| 1 | `cloud-penetration-testing` | This skill should be used when the user asks to "perform cloud penetration testing", "asse… |
| 2 | `container-escape-techniques` | Container escape playbook. Use when operating inside a Docker container, LXC, or Kubernete… |
| 3 | `aws-penetration-testing` | This skill should be used when the user asks to "pentest AWS", "test AWS security", "enume… |
| 4 | `sandbox-escape-techniques` | Sandbox escape playbook. Use when breaking out of Python sandbox, Lua sandbox, seccomp fil… |
| 5 | `r2-upload` | Upload files to Cloudflare R2, AWS S3, or any S3-compatible storage (like MinIO) and gener… |
| 6 | `kubernetes-pentesting` | Kubernetes penetration testing playbook. Use when targeting Kubernetes clusters via API se… |
| 7 | `xss-html-injection` | This skill should be used when the user asks to "test for XSS vulnerabilities", "perform c… |
| 8 | `websocket-security` | WebSocket handshake, CSWSH, tooling (wsrepl, ws-harness, Burp), and common flaws. Use when… |
| 9 | `top-web-vulnerabilities` | This skill should be used when the user asks to "identify web application vulnerabilities"… |
| 10 | `test-environments` | Design environment strategy for testing across dev, CI, preview, staging, and production —… |

## Active Directory & Windows

| Priority | Skill | Description |
|---|---|---|
| 1 | `ntlm-relay-coercion` | NTLM relay and authentication coercion playbook. Use when capturing and relaying NTLM auth… |
| 2 | `windows-privilege-escalation` | Windows local privilege escalation playbook. Use when you have low-privilege shell access … |
| 3 | `windows-lateral-movement` | Windows lateral movement playbook. Use when pivoting between Windows hosts via PsExec, WMI… |
| 4 | `active-directory-kerberos-attacks` | Kerberos attack playbook for Active Directory. Use when targeting AD authentication via AS… |
| 5 | `active-directory-certificate-services` | AD Certificate Services attack playbook. Use when targeting misconfigured AD CS for privil… |
| 6 | `active-directory-acl-abuse` | Active Directory ACL abuse playbook. Use when exploiting misconfigured AD permissions incl… |
| 7 | `windows-av-evasion` | AV/EDR evasion playbook for Windows. Use when bypassing AMSI, ETW, .NET assembly detection… |
| 8 | `type-juggling` | PHP type juggling and weak comparison (`==`) bypass. Use when authentication, HMAC/signatu… |
| 9 | `linux-privilege-escalation` | Linux privilege escalation playbook. Use when you have low-privilege shell access and need… |
| 10 | `linux-lateral-movement` | Linux lateral movement playbook. Use after gaining initial access to pivot across Linux ho… |

## Linux Privilege Escalation & Post-Exploit

| Priority | Skill | Description |
|---|---|---|
| 1 | `privilege-escalation-methods` | This skill should be used when the user asks to "escalate privileges", "get root access", … |
| 2 | `linux-shell-scripting` | This skill should be used when the user asks to "create bash scripts", "automate Linux tas… |
| 3 | `linux-privilege-escalation` | Linux privilege escalation playbook. Use when you have low-privilege shell access and need… |
| 4 | `linux-lateral-movement` | Linux lateral movement playbook. Use after gaining initial access to pivot across Linux ho… |
| 5 | `kernel-vuln-analyzer` | Analyze Linux kernel vulnerabilities from KASAN/UBSAN/BUG crash logs or CVE descriptions. … |
| 6 | `kernel-exploitation` | Linux kernel exploitation playbook. Use when exploiting kernel vulnerabilities (UAF, OOB, … |
| 7 | `windows-lateral-movement` | Windows lateral movement playbook. Use when pivoting between Windows hosts via PsExec, WMI… |
| 8 | `stack-overflow-and-rop` | Stack overflow and ROP playbook. Use when exploiting buffer overflows to hijack control fl… |
| 9 | `linux-security-bypass` | Linux security mechanism bypass playbook. Use when facing restricted bash/rbash, read-only… |

## Binary Exploitation & Reverse Engineering

| Priority | Skill | Description |
|---|---|---|
| 1 | `ctf-pwn` | Provides binary exploitation techniques for CTF challenges. Use when you already have a vu… |
| 2 | `symbolic-execution-tools` | Symbolic execution and constraint solving playbook. Use when solving CTF reversing challen… |
| 3 | `stack-overflow-and-rop` | Stack overflow and ROP playbook. Use when exploiting buffer overflows to hijack control fl… |
| 4 | `03-exploit-development` | Proof-of-concept development, payload crafting, shellcode analysis, and exploitation techn… |
| 5 | `windows-av-evasion` | AV/EDR evasion playbook for Windows. Use when bypassing AMSI, ETW, .NET assembly detection… |
| 6 | `vm-and-bytecode-reverse` | Custom VM and bytecode reverse engineering playbook. Use when CTF challenges or protected … |
| 7 | `vercel-composition-patterns` | React composition patterns that scale. Use when refactoring components with boolean prop p… |
| 8 | `reverse-engineering` | Evidence-first reverse engineering of compiled programs to find their defects — triage fro… |
| 9 | `obsidian-markdown` | Create and edit Obsidian Flavored Markdown with wikilinks, embeds, callouts, properties, a… |
| 10 | `obsidian-cli` | Interact with Obsidian vaults using the Obsidian CLI to read, create, search, and manage n… |

## Web3 & Smart Contracts

| Priority | Skill | Description |
|---|---|---|
| 1 | `web3-audit` | Smart contract security audit — 10 DeFi bug classes (accounting desync, access control, in… |
| 2 | `smart-contract-vulnerabilities` | Smart contract vulnerability playbook. Use when auditing Solidity/EVM contracts for reentr… |
| 3 | `shift-left-testing` | Move quality earlier in the development lifecycle. Covers dev/QA pairing patterns, Three A… |
| 4 | `route-to-openapi` | Generates RESTful API documentation (OpenAPI 3.0 / Swagger spec) by scanning route definit… |
| 5 | `research-add-fields` | Add field definitions to existing research outline. |
| 6 | `qa-metrics` | Define, track, and act on QA metrics: test coverage percentage, flakiness rate, defect esc… |
| 7 | `pentest-checklist` | This skill should be used when the user asks to "plan a penetration test", "create a secur… |
| 8 | `new` | Create a new engagement workspace. Usage: /new <platform> <program> [--type web-app/api/mo… |
| 9 | `mobile-pentest-plan` | Generate a mobile app penetration testing plan based on MASTG methodology and NowSecure pr… |
| 10 | `hackerone-brain-mcp` | Use the H1 Brain MCP Server to pull HackerOne program policies, scope definitions, and dis… |

## Fuzzing

| Priority | Skill | Description |
|---|---|---|
| 1 | `ruzzy` | Sets up and runs Ruzzy, Trail of Bits' coverage-guided Ruby fuzzer and the only production… |
| 2 | `libafl` | Builds custom fuzzers with LibAFL, the modular Rust fuzzing library. Covers composing obse… |
| 3 | `atheris` | Sets up and runs Atheris, the coverage-guided Python fuzzer built on libFuzzer. Covers Tes… |
| 4 | `ossfuzz` | Enrolls a project in OSS-Fuzz, Google's free continuous fuzzing service for open source, a… |
| 5 | `libfuzzer` | Sets up and runs libFuzzer, the coverage-guided fuzzer built into LLVM, on C/C++ code that… |
| 6 | `coverage-analysis` | Measures and interprets what a fuzzing campaign actually reaches, using llvm-cov, lcov, or… |
| 7 | `cargo-fuzz` | Sets up and runs cargo-fuzz, the standard fuzzing tool for Cargo-based Rust projects. Cove… |
| 8 | `aflpp` | Sets up and runs AFL++ for multi-core fuzzing of C/C++ projects built with afl-clang-fast … |
| 9 | `address-sanitizer` | Builds and runs code under AddressSanitizer to catch buffer overflows, use-after-free, and… |
| 10 | `web2-recon` | Web2 recon pipeline — subdomain enumeration (subfinder, Chaos API, assetfinder), live host… |

## Recon Tooling (Burp / Nuclei / httpx)

| Priority | Skill | Description |
|---|---|---|
| 1 | `web2-recon` | Web2 recon pipeline — subdomain enumeration (subfinder, Chaos API, assetfinder), live host… |
| 2 | `pentest-commands` | This skill should be used when the user asks to "run pentest commands", "scan with nmap", … |
| 3 | `websocket-security` | WebSocket handshake, CSWSH, tooling (wsrepl, ws-harness, Burp), and common flaws. Use when… |
| 4 | `script-library` | Query, safely use, and rate reusable offensive-security methods in the shared bb-huge scri… |
| 5 | `scanning-tools` | This skill should be used when the user asks to "perform vulnerability scanning", "scan ne… |
| 6 | `red-team-tools` | This skill should be used when the user asks to "follow red team methodology", "perform bu… |
| 7 | `poc` | Build a proof-of-concept / reproduction steps for a candidate finding — HTTP requests (cur… |
| 8 | `burp-suite-testing` | This skill should be used when the user asks to "intercept HTTP traffic", "modify web requ… |

## Evidence, PoC & Reporting

| Priority | Skill | Description |
|---|---|---|
| 1 | `hackenproof-poc-grader` | Grade the evidence quality of a HackenProof bug bounty report before forming a severity op… |
| 2 | `vulnerability-triage-brocards` | This skill should be used when the user asks to "triage a vulnerability report", "assess a… |
| 3 | `report-writing` | Bug-bounty report writing with evidence-backed content, free-form structure, adaptive Mark… |
| 4 | `hackenproof-triage-mistakes` | Accumulated HackenProof triage mistakes and corrections. Load at the start of every triage… |
| 5 | `hackenproof-triage-marketplace` | HackenProof bug bounty triage workflow for opencode Code plugin marketplace operations. Us… |
| 6 | `asciinema-poc` | Record a terminal PoC with asciinema, convert it to GIF/PNG with agg, upload it to postima… |
| 7 | `write-report` | Write a disclosure-quality bug bounty report for a finding, matching the HackerOne report … |
| 8 | `triage` | Batch-validate ALL findings through the 7-Question Gate. Kills weak findings in bulk. Usag… |
| 9 | `submit` | Draft and submit a vulnerability report to the bug bounty platform. Reads scope.yaml for p… |
| 10 | `severity` | Estimate the severity of a vulnerability finding and produce a CVSS 3.1 vector + impact fr… |

## bb-huge Portal & Workflow Core

| Priority | Skill | Description |
|---|---|---|
| 1 | `bb-huge` | Use when operating an authorized bug-bounty program in a bb-huge workspace, including star… |
| 2 | `bb-cli` | Use when an agent needs to read or mutate bb-huge Portal records (observations, hypotheses… |
| 3 | `script-library` | Query, safely use, and rate reusable offensive-security methods in the shared bb-huge scri… |
| 4 | `remember` | Log a finding or pattern to persistent brain memory. Auto-fills from session context. Usag… |
| 5 | `bb-methodology` | Use at the START of any bug bounty hunting session, when switching targets, or when feelin… |
| 6 | `webhook-oob` | Provision and operate bb-huge OOB webhook endpoints for blind/async vulnerability testing.… |
| 7 | `vulnerability-evaluation` | Validate a bb-huge candidate against program rules and real security controls, produce a c… |
| 8 | `variant-analysis` | Hunts for the other instances of a bug already found — the variants of one root cause acro… |
| 9 | `top-web-vulnerabilities` | This skill should be used when the user asks to "identify web application vulnerabilities"… |
| 10 | `testing-in-production` | Safe-release techniques DURING rollout: feature flags, progressive rollouts, canary analys… |

---

## How bb-skill-master maintains this file

After each session, `bb-skill-master`:
1. Reviews which skills were loaded vs. actually consulted
2. Promotes effective skills (move up in priority)
3. Demotes skills that were loaded but never used
4. Adds new skills that were created mid-session
5. Re-runs the indexer when new skills are added to `.opencode/skills/`

Re-generate from scratch: `python3 .opencode/skills/bb-huge/scripts/gen-skill-recalls.py`