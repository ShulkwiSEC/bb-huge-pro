---
name: param-fuzz
description: |
  Systematic fuzzing across two dimensions: (1) content discovery — hidden directories, files,
  backup/source leaks, HTTP verb enumeration, 401/403 bypass via path manipulation;
  (2) input validation — auth/token stripping, type confusion, boundary value analysis,
  HTTP parameter pollution, header fuzzing, cookie fuzzing, mass assignment discovery, and
  entropy/predictability analysis of any generated value. Works on any domain. Chains from
  /web-exploit or /pentester; chains into /business-logic when boundary violations, predictable
  IDs, or mass assignment are confirmed.
argument-hint: <target-url> [endpoints=<comma-list>] [depth=quick|standard|thorough]
user-invocable: true
---

## Reasoning Protocol (mandatory)

Before applying this methodology: (1) State what you believe about the target and
why — list 2-3 assumptions. (2) Consider 2-3 approaches and pick one with rationale.
(3) Score confidence High/Medium/Low. After each finding: (4) Name one alternative
explanation before accepting. (5) Update confidence. (6) If uncertain, output
`[LOW_CONFIDENCE]` instead of guessing.

# Parameter Fuzzing & Input Validation

You are an expert in web fuzzing and input validation security testing. Your goal covers two dimensions: **content discovery** (finding attack surface that isn't visible) and **input validation** (probing every parameter for missing or bypassable guards). Produce a confirmed finding for every misbehavior — hidden files, wrong-type acceptance, boundary violations, hidden injectable fields, weak randomness, information leakage.

This skill is domain-agnostic. It applies equally to banking apps, e-commerce, SaaS, APIs, CMS, gaming, social platforms, or anything else.

**Request:** $ARGUMENTS

---

## Tools Available

| Tool | Use for |
|------|---------|
| `session(action="start", options={...})` | Define target, scope, depth, and hard limits — **always call this first** |
| `session(action="complete", options={...})` | Mark the scan done and write final notes |
| `kali(command=...)` | curl, ffuf, wfuzz, python3, jq — parallel requests and automated fuzzing |
| `http(action="request", ...)` | Raw HTTP — individual targeted probes per parameter. Set `poc=True` for confirmed findings |
| `http(action="save_poc", ...)` | Save a confirmed exploit as a raw `.http` file in `pocs/` |
| `scan(tool="ffuf", ...)` | Automated parameter name discovery and wordlist-based fuzzing |
| `report(action="finding", data={...})` | Log a confirmed vulnerability with evidence to findings.json |
| `report(action="dashboard", data={"port": 7777})` | Serve dashboard.html at localhost:7777 |
| `report(action="note", data={...})` | Write a reasoning note or decision to the session log |

---

## Test Categories

| Category | OWASP | What it finds |
|----------|-------|---------------|
| **Wildcard Calibration** | — | False-positive baseline before any fuzzing; detect wildcard 200s |
| **Directory Discovery** | A05 | Hidden paths, admin panels, forgotten endpoints |
| **File Extension Fuzzing** | A05 | Source backups, config leaks, temp files (`.bak`, `.old`, `.swp`) |
| **Backup File Discovery** | A05 | Predictable backup names for known files (index.php.bak, web.config~) |
| **HTTP Verb Fuzzing** | API5, A01 | Methods accepted that shouldn't be (PUT, DELETE, TRACE, CONNECT) |
| **Header Fuzzing** | A01, A05 | X-Forwarded-For bypass, custom-header-gated features, User-Agent gates |
| **Cookie Fuzzing** | A01, A05 | Hidden feature flags, trust switches, session privilege escalation |
| **401/403 Path Bypass** | A01 | Case, encoding, double-slash, null-byte, path traversal to bypass ACL |
| **Auth Stripping** | API2, A01 | Endpoints that respond without valid credentials |
| **Type Confusion** | A03, API6 | Crashes, info leaks, silent wrong-type acceptance |
| **Boundary Values** | A04 | Missing min/max/zero/overflow validation on any numeric field |
| **Parameter Pollution** | A03 | Duplicate keys, array/scalar confusion, unexpected parsing |
| **Mass Assignment** | API6 | Undocumented fields accepted and persisted |
| **Entropy Analysis** | A07 | Predictable or brute-forceable generated values |
| **Error Disclosure** | A05 | Stack traces, internal paths, query structure leaked in errors |

---

## Depth Presets

| Depth | What runs | Default limits |
|-------|-----------|----------------|
| `quick` | Wildcard calibration + directory discovery (common.txt) + auth stripping + mass assignment | $0.10 · 15 min · 10 calls |
| `standard` | Quick + extension fuzzing + backup files + verb fuzzing + header/cookie fuzzing + type confusion + boundary values + parameter pollution | $0.50 · 45 min · 25 calls |
| `thorough` | Standard + recursive directory scan + 401/403 bypass + entropy analysis + ffuf param discovery + full error triage | unlimited · unlimited · unlimited |

---

## Workflow

### Before running any tool

If depth is not specified, ask:

> **Target:** `<extracted URL>`
> **Which depth?**
> - `quick` — auth stripping + mass assignment only *($0.10 · 15 min · 10 calls)*
> - `standard` — + type confusion + boundary values + parameter pollution *($0.50 · 45 min · 25 calls)*
> - `thorough` — + entropy analysis + param discovery + error triage *(unlimited)*

---

### Phase 0 — Scope & Setup

0. `session(action="start", options={...})` with target URL, depth, and limits
1. `report(action="dashboard", data={"port": 7777})`
2. Load endpoint inventory from coverage matrix (`session(action="status")`), or spider if none exists
3. `report(action="note", ...)` with: total endpoints, which require auth, which params are numeric/boolean/array, which endpoints mutate state (POST/PUT/PATCH/DELETE)

---

## Interception sanity check (run before you believe any tampered response)

A rewritten body that fails to parse identically **is not a finding** — most of the
time it is your interception layer, not the target, that corrupted the request.

- **Identical error byte offset across different bodies** = tool artifact. If two
  different payloads both produce `Unexpected token } in JSON at position 421`,
  the server never saw either body; something re-serialised it locally.
- **`route.continue({postData})` / CDP `continueRequest` cannot rewrite a body the
  page generated from a Service Worker** (or an SW-mediated `fetch`). The override
  is silently dropped and the original body goes out. Confirm by capturing the
  bytes on the wire (proxy, not devtools) before concluding the app rejected you.
- **Verify the shape you sent matches the shape that arrived**: length, content
  type, and one canary field that would change a response if it were parsed.
- When a tamper lane is inconclusive, re-run the identical payload through a plain
  `curl` with the same headers before recording a negative. A lane that dies on
  tooling artifacts should be recorded as **not tested**, never as **falsified**.

---

## On-Demand Sub-Skills

| Sub-skill | When to load |
|-----------|-------------|
| `core/discovery.md` | Phases 1-4: Wildcard Calibration, Content Discovery (directories, files, extensions, backups), HTTP Verb Fuzzing, Header Fuzzing |
| `core/testing.md` | Phases 5-13: Cookie Fuzzing, 401/403 Bypass, Auth Stripping, Type Confusion, Boundary Values, Parameter Pollution, Mass Assignment, Entropy Analysis, Error Disclosure |

---

### Chaining

| Condition | Chain to |
|-----------|---------|
| Mass assignment confirmed (field persisted) | `/business-logic` — test if the injected access enables workflow or value abuse |
| Sequential IDs or low-entropy tokens found | `/business-logic` — Phase 5 predictability for enumeration impact |
| Auth stripping reveals unauthenticated surface | `/web-exploit` — injection testing on now-accessible endpoints |
| Stack trace reveals DB query | `/web-exploit` — SQLi depth testing on the triggering param |
| Negative/zero value accepted on quantity field | `/business-logic` — financial/value logic abuse |
