# Memory System Escalation — Combined Removal + Upgrade Report

> **Historical record — vulnerability-evaluation recommendation superseded
> 2026-09-18.** The removal sections below concern the legacy `eval-rules/2`
> intake evaluator, not the active field-aware `vuln-eval-2` lifecycle core.
> They must not be used as current implementation instructions.

**Date:** 2026-09-15  
**Author:** opencode  
**Program:** council.gov.sd (Incident Recovery)  
**Subject:** Remove Pattern Intelligence and Vulnerability Evaluation; replace with an auto-scaling memory system that captures real hunting knowledge.

**Also reported by:** codex (2026-09-15, `memory/inbox/harness-feedback/2026-09-15-pattern-intelligence-blackbox-gating.md`)

---

## Executive Summary

Two features were built to improve bug bounty hunting: Pattern Intelligence (2,178 lines of Python, 7 MCP tools, 10 commits in one day) and Vulnerability Evaluation (hard gates in `app/evaluation.py`). Both fail in practice:

- **Pattern Intelligence** wastes ~11-15K tokens per session on pattern matching that returns nothing useful against real targets. Its own README says "proposed design; no production implementation" while the code is fully deployed.
- **Vulnerability Evaluation** blocks all info-disclosure, misconfiguration, and enumeration findings because its gates assume every vulnerability needs baseline/modified artifact pairs. All 4 of our confirmed findings are stuck in `NEEDS_VALIDATION`.

Meanwhile, the actual memory system — the thing that should capture what works, what fails, and what to try next — is a skeleton. 3,894 total lines, but:

| Section | Status |
|---------|--------|
| Lessons | Empty (10 lines, no entries) |
| Failures | Empty (4 lines, no entries) |
| Observations | Empty (4 lines, no entries) |
| Reasoning | Empty (README only) |
| Techniques | 3 files (1 from external source) |
| Patterns | 3 files (2 examples, 1 empty index) |
| Tools | 1 file (WPScan only) |
| Programs | 2 entries (neither is council.gov.sd) |

**The system has elaborate matching and gating infrastructure but nothing to match against and nothing to gate.** The fix is to remove the token-wasting features and invest in a memory system that actually scales with hunting experience.

---

## Part 1: What to Remove

### 1A. Pattern Intelligence — Token Waste

| Component | Lines | Token cost per session |
|-----------|-------|----------------------|
| `app/patterns.py` | 317 | — |
| `app/pattern_compiler.py` | 601 | — |
| `app/pattern_matching.py` | 364 | — |
| `app/pattern_composition.py` | 124 | — |
| `app/pattern_schema.py` | 683 | — |
| `app/pattern_projection.py` | 89 | — |
| **Total code** | **2,178** | — |
| MCP tools (7) | ~100 in mcp_server.py | 11-15K tokens/session |
| Skill instructions (8 sources) | Embedded in all harnesses | Mandatory pre-hunt overhead |
| Architecture docs | 955 lines | — |
| Pattern definitions | 4 files, 156 lines | — |

**Why it wastes tokens:** Every harness instructs the agent to call `bb_match_patterns` at program load. The matcher runs, returns nothing useful (our target is Zimbra, the patterns are for mobile apps and generic stored-XSS), and the agent burns 11-15K tokens before touching the target.

**Commits to revert:**

| Hash | Message |
|------|---------|
| `8a886ac` | `feat(patterns): ship operational matching surfaces` |
| `60a828b` | `feat(patterns): Pattern Intelligence schema + compiled registry core` |
| `6ca704d` | `docs(patterns): teach all providers operational workflow` |
| `7c96bf9` | `fix(patterns): harden operational trust boundaries` |
| `2b9e025` | `merge: integrate Claude Pattern Intelligence compiler core` |
| `9d207fe` | `fix(patterns): align runtime predicate AST` |
| `83a6c3f` | `feat(patterns): add gated plan composition` |
| `bbea73f` | `feat(patterns): add bounded agent projections` |
| `4c1a8a2` | `feat(patterns): add deterministic matching engine` |
| `615762e` | `docs(patterns): define Pattern Intelligence architecture` |

### 1B. Vulnerability Evaluation — Finding Blocker

| Component | What it does | Why it blocks |
|-----------|-------------|--------------|
| `app/evaluation.py` gates | Hard gates requiring baseline/modified artifact pairs | Info-disclosure findings have no "modified" artifact |
| Scope resolution | Requires normalized `TargetContext` policy | Wildcard scopes (`*.council.gov.sd`) stay `UNKNOWN` forever |
| `attacker_controlled_input` gate | Requires POST body or form field | URL path parameters and protocol commands not recognized |

**All 4 confirmed findings blocked:**

| Finding | Severity | Evaluator Decision |
|---------|----------|-------------------|
| Admin Console Partial Patching | Medium 6.5 | `NEEDS_VALIDATION` |
| Freebusy User Enumeration | Medium 5.3 | `NEEDS_VALIDATION` |
| Freebusy Appointment Leak | Low 3.7 | `NEEDS_VALIDATION` |
| SMTP VRFY Enumeration | Low 3.1 | `NEEDS_VALIDATION` |

**Commits to revert:**

| Hash | Message |
|------|---------|
| `53db678` | `feat(evaluation): make pre-submission evaluation fully autonomous` |
| `69bf011` | `feat(evaluation): pre-submission vulnerability evaluation gate` |
| `652165d` | `fix(migrations): backfill evaluation columns` |

---

## Part 2: What to Build — Auto-Scaling Memory

The current memory is a static Obsidian vault with empty sections. It doesn't learn from sessions. The replacement should be a **session-extraction pipeline** that automatically captures hunting knowledge and makes it immediately available to the next session.

### 2A. What's Missing Today

| Memory type | Current state | What it should capture |
|-------------|--------------|----------------------|
| **Dead ends** | Empty | "Zimbra REST LFI returns 403 on 8.8.15_P46+ — don't retest" |
| **False positives** | Empty | "SMTP relay test without EHLO gives false 250 — always include EHLO first" |
| **Effective techniques** | 1 external file | "Freebusy endpoint leaks appointment data without auth on Zimbra 8.8.15" |
| **Technology fingerprints** | None | "Zimbra admin console build timestamp format: v=YYMMDDHHMMSS" |
| **Defensive patterns** | None | "mail.council.gov.sd shuts down all ports when probed — wait for recovery" |
| **Program notes** | 2 entries (not this program) | "council.gov.sd is VPN-only, private IP 172.23.1.21" |
| **Tool caveats** | 1 file (WPScan) | "nuclei Zimbra templates require version-specific selection" |
| **Report precedents** | None | "Zimbra version mismatch = Medium 6.5 per CVSS 3.1" |

### 2B. The Auto-Scaling Design

Replace the static memory vault with a **write-heavy, read-optimized** system that extracts knowledge from every session.

#### Layer 1: Session Extraction (Automatic)

After every hunting session, extract:

```yaml
session_extract:
  dead_ends:
    - what: "CVE-2024-45519 postjournal RCE"
      why: "Port 10031 not exposed, service not running"
      target_pattern: "Zimbra 8.8.15"
      
  false_positives:
    - what: "SMTP relay without EHLO"
      why: "Missing EHLO causes false 250 on RCPT TO"
      fix: "Always include EHLO in SMTP conversation"
      
  techniques_that_worked:
    - what: "Calendar freebusy user enumeration"
      how: "GET /home/{user}@domain/cal?fmt=freebusy"
      evidence: "Response size differential + appointment IDs"
      severity: "Medium"
      
  defensive_patterns:
    - what: "Service shutdown on probing"
      trigger: "Multiple rapid probes to admin console"
      behavior: "All ports close simultaneously, recover after ~30min"
      
  technology_fingerprints:
    - what: "Zimbra admin console build timestamp"
      format: "v=YYMMDDHHMMSS in HTML source"
      note: "Admin console and main UI can have different build versions"
```

#### Layer 2: Cross-Session Accumulation (Automatic)

Build a **technology-specific knowledge base** that grows with each hunt:

```
memory/
  technologies/
    zimbra/
      dead-ends.md          # CVEs that don't apply, paths that return 403
      effective-techniques.md  # What actually worked
      defensive-behaviors.md   # How the target responds to probing
      fingerprints.md          # Version formats, build timestamps, default paths
      false-positives.md       # Things that look like bugs but aren't
    wordpress/
      ...
    nginx/
      ...
```

Each file starts empty and grows as sessions contribute. The next agent hunting a Zimbra target reads these files first and skips the dead ends automatically.

#### Layer 3: Program-Specific Memory (Automatic)

After each program session, write a program memory file:

```
memory/programs/<slug>/
  <slug>.md               # What worked, what didn't, what to try next
  attack-surface.md       # Confirmed live services, versions, tech stack
  defensive-posture.md    # How the target responds to testing
  findings-history.md     # What was found, severity, submission status
```

Currently only `nournet` and `specialized-main` exist. council.gov.sd should have one too.

#### Layer 4: Hunting Heuristics (Accumulated)

Extract decision-making rules from successful hunts:

```markdown
## Heuristic: Zimbra version mismatch
- If admin console and main UI show different build versions, the admin 
  console is likely unpatched
- Check admin console timestamp against known patch release dates
- Admin console on port 7071 is often forgotten during patching

## Heuristic: VPN-only targets
- If main target resolves to private IP, check for public-facing 
  services on the same infrastructure
- Certificate transparency logs may reveal additional subdomains
- Related government domains may share infrastructure patterns

## Heuristic: Defensive shutdown detection
- If all ports close simultaneously after probing, the target has 
  active IR capability
- Wait for recovery before continuing
- The version disclosure finding likely triggered the response
```

### 2C. Implementation: Session-End Hook

Add a **mandatory session-end extraction step** to every harness skill:

```markdown
## Session End: Memory Extraction

Before ending a session, extract hunting knowledge:

1. **Dead ends:** What did you try that didn't work? Why?
2. **False positives:** What looked like a bug but wasn't?
3. **Techniques that worked:** What actually produced findings?
4. **Defensive patterns:** How did the target respond to testing?
5. **Technology fingerprints:** What version formats, default paths, 
   or behaviors did you discover?
6. **Program notes:** What's unique about this target?

Write each to the appropriate memory/ directory. One note per 
discovery. Include the target technology, not just the program name, 
so knowledge accumulates across programs.

Do NOT write: credentials, tokens, raw responses, personal data.
```

This is the opposite of Pattern Intelligence: instead of matching a static knowledge base before hunting, you **build** the knowledge base after hunting. The knowledge comes from real sessions, not curated examples.

### 2D. Read Path: Technology-First Lookup

When starting a new session, the agent reads memory in this order:

1. **Program-specific memory** — what was tried before on this exact target
2. **Technology-specific memory** — what works/doesn't work for this tech stack
3. **General heuristics** — accumulated decision rules
4. **Dead ends** — what NOT to waste time on

This replaces the Pattern Intelligence "match at program load" with a targeted, relevant lookup that costs ~2-3K tokens instead of ~11-15K.

---

## Part 3: Token Budget Comparison

| System | Tokens per session | Value |
|--------|-------------------|-------|
| Pattern Intelligence (current) | 11-15K | Zero — patterns don't match real targets |
| Vulnerability Evaluation (current) | 3-5K | Negative — blocks valid findings |
| **Total overhead (current)** | **14-20K** | **Negative** |
| | | |
| Memory read (proposed) | 2-3K | High — relevant dead ends and techniques |
| Session extraction (proposed) | 1-2K (at session end) | High — builds knowledge base |
| **Total overhead (proposed)** | **3-5K** | **Positive and growing** |

The proposed system costs 70% less and provides increasing value over time.

---

## Part 4: Related Commits

### Pattern Intelligence (remove)

| Hash | Message | Date |
|------|---------|------|
| `8a886ac` | `feat(patterns): ship operational matching surfaces` | 2026-09-15 |
| `60a828b` | `feat(patterns): Pattern Intelligence schema + compiled registry core` | 2026-09-15 |
| `6ca704d` | `docs(patterns): teach all providers operational workflow` | 2026-09-15 |
| `7c96bf9` | `fix(patterns): harden operational trust boundaries` | 2026-09-15 |
| `2b9e025` | `merge: integrate Claude Pattern Intelligence compiler core` | 2026-09-15 |
| `9d207fe` | `fix(patterns): align runtime predicate AST` | 2026-09-15 |
| `83a6c3f` | `feat(patterns): add gated plan composition` | 2026-09-15 |
| `bbea73f` | `feat(patterns): add bounded agent projections` | 2026-09-15 |
| `4c1a8a2` | `feat(patterns): add deterministic matching engine` | 2026-09-15 |
| `615762e` | `docs(patterns): define Pattern Intelligence architecture` | 2026-09-15 |

### Vulnerability Evaluation (remove)

| Hash | Message | Date |
|------|---------|------|
| `53db678` | `feat(evaluation): make pre-submission evaluation fully autonomous` | 2026-09-15 |
| `69bf011` | `feat(evaluation): pre-submission vulnerability evaluation gate` | 2026-09-14 |
| `652165d` | `fix(migrations): backfill evaluation columns` | 2026-09-14 |

### Memory system (existing foundation)

| Hash | Message | Date |
|------|---------|------|
| `6a8fd91` | `add all want to commit within the repo which is all the skills and all the mcps` | 2026-09-14 |
| `d9a7405` | `feat(harness): persist hunts and capture provider feedback` | 2026-09-12 |
| `e3469c1` | `Add webhook OOB workflow and request inspector` | 2026-09-12 |
| `2b8adaf` | `Add operator inbox, unify evidence/attachments into artifacts` | (earlier) |
| `03b2323` | `Expand repository memory and Graphify architecture` | (earlier) |

---

## Part 5: What This Report Replaces

This single report consolidates and supersedes:

1. **`reports/vulnerability-evaluation-removal-report.md`** — evaluation gates blocking findings
2. **`memory/inbox/harness-feedback/2026-09-15-pattern-intelligence-blackbox-gating.md`** — codex's pattern intelligence feedback
3. The missing "memory escalation" report that should have existed from day one

---

## Part 6: Acceptance Criteria

- [ ] Pattern Intelligence MCP tools removed from `mcp_server.py`
- [ ] Pattern Intelligence code removed from `app/patterns*.py`
- [ ] Pattern Intelligence instructions removed from all harness skills
- [ ] Vulnerability Evaluation hard gates removed or set to advisory
- [ ] `memory/programs/council-gov-sd/` created with session knowledge
- [ ] `memory/technologies/zimbra/` created with dead ends, techniques, fingerprints
- [ ] Session-end memory extraction added to all harness skills
- [ ] At least 5 dead ends, 3 techniques, 2 false positives, and 1 defensive pattern captured from this session
- [ ] Next Zimbra hunt reads memory first and skips known dead ends

---

## Appendix A: Knowledge to Extract from This Session

Immediately after this report, the following should be written to memory:

### Dead ends (don't retest)
- CVE-2024-45519 postjournal RCE: port 10031 not exposed
- CVE-2025-66376: only affects Zimbra 10.x, not 8.8.15
- CVE-2024-33535 packages LFI: admin console closed before confirmation
- REST LFI (`/home/user/~/?autodrag=`): returns 403, mitigated
- JSP shell drop: shells removed from instance
- SOAP auth error enumeration: all responses identical regardless of user validity
- Default credentials (admin/admin, admin/zimbra): no access
- SMTP open relay: false positive without EHLO, real result is "Relay access denied"

### Techniques that worked
- Calendar freebusy user enumeration: `GET /home/{user}@council.gov.sd/cal?fmt=freebusy`
- Calendar appointment data leak: appointment IDs visible in freebusy response
- SMTP VRFY user enumeration: valid vs invalid user response differential
- Build timestamp extraction: `v=YYMMDDHHMMSS` in HTML source

### False positives
- SMTP relay test without EHLO: external RCPT TO returns 250 even when relay is denied

### Defensive patterns
- Service shutdown: all ports close simultaneously after probing, recover after ~30min
- Admin console closure: port 7071 closed specifically after version disclosure probing

### Technology fingerprints
- Zimbra 8.8.15_GA_4717 admin console build timestamp format
- Two build versions possible on same instance (admin vs main UI)
- Admin SOAP API only on port 7071, not 443

### Program notes
- VPN-only target, private IP 172.23.1.21
- Active IR/detection capability
- Related domain: mail.mof.gov.sd (Zimbra, potentially shared infrastructure)
