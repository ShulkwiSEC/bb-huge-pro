# bb-huge Developer Agent Prompt

> **Archived prompt — do not execute Task 2.** Its vulnerability-evaluation
> removal guidance was superseded on 2026-09-18 by the mandatory shared
> `vuln-eval-2` lifecycle documented in `.claude/references/vulnerability-evaluation.md`.

Use this prompt when delegating infrastructure/tooling work to Claude Code, Codex, or similar agents. This covers fixing, upgrading, and maintaining the bb-huge tooling and agentic system — not bug bounty hunting.

---

## What is bb-huge?

bb-huge is a bug bounty hunting workspace with:
- **Flask portal** (`app/`) — models, routes, API, MCP bridge
- **MCP server** (`mcp_server.py`) — tool definitions that agents call
- **Harness skills** (`.claude/skills/`, `.codex/skills/`, `.opencode/skills/`) — instructions for each agent provider
- **Memory system** (`memory/`) — Obsidian vault for hunting knowledge, lessons, techniques
- **Portal DB** (SQLite) — findings, hypotheses, observations, patterns, evaluations
- **Continuity** (`bb-continuity`) — session persistence across restarts
- **Bugbounty.sa integration** (`bugbounty_sa/`) — platform-specific CLI/MCP

## Rules

- Read before writing. Every file you touch has context — read it first.
- Don't add dependencies unless the task truly needs one.
- Don't add features that aren't asked for.
- Run tests if they exist. Run typecheck/lint if they exist.
- One commit per logical change. Commit messages start with a conventional prefix.
- Never commit secrets, tokens, or credentials.

---

## Task 1: Remove Pattern Intelligence

### What it is
A 2,178-line Python subsystem with 7 MCP tools that does deterministic pattern matching against a curated knowledge base. Built to find reusable vulnerability patterns across programs.

### Why remove it
- Wastes ~11-15K tokens per session on pattern matching that returns nothing useful
- Its own README says "proposed design; no production implementation" while the code is fully deployed
- Every harness skill instructs agents to call pattern tools at program load — mandatory overhead
- The 4 pattern definitions don't match real targets (they're for generic mobile apps and stored-XSS)
- Codex confirmed this independently: `memory/inbox/harness-feedback/2026-09-15-pattern-intelligence-blackbox-gating.md`

### Reports documenting this
- `reports/pattern-intelligence-removal-report.md` — full analysis with commit list, token math, file inventory
- `reports/memory-escalation-combined-report.md` — Part 1A: removal scope
- `memory/inbox/harness-feedback/2026-09-15-pattern-intelligence-blackbox-gating.md` — Codex's independent report

### Commits to revert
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

### Files to delete
| File | Lines |
|------|-------|
| `app/patterns.py` | 317 |
| `app/pattern_compiler.py` | 601 |
| `app/pattern_matching.py` | 364 |
| `app/pattern_composition.py` | 124 |
| `app/pattern_schema.py` | 683 |
| `app/pattern_projection.py` | 89 |
| `documentations/pattern-intelligence/README.md` | 955 |
| `tests/test_patterns_api.py` | — |

### Files to edit
| File | Change |
|------|--------|
| `mcp_server.py` | Remove 7 tool definitions: `bb_list_patterns`, `bb_get_pattern`, `bb_match_patterns`, `bb_compose_patterns`, `bb_list_pattern_instances`, `bb_get_pattern_trace`, `bb_propose_pattern_change` (~100 lines in dispatch logic) |
| `.claude/skills/bb-huge/SKILL.md` | Remove Pattern Intelligence tool table and "at program load" instruction |
| `.codex/skills/bb-huge/SKILL.md` | Same |
| `.opencode/skills/bb-huge/SKILL.md` | Same |
| `.claude/CLAUDE.md` | Remove line 75 pattern match instruction |
| `.claude/rules/memory.md` | Remove line 62 pattern match instruction |
| `.codex/rules/memory.md` | Same |
| `.opencode/rules/memory.md` | Same |
| `references/pattern-intelligence.md` | Delete or mark as opt-in only |

### Do NOT touch
- `memory/patterns/` directory — those are markdown reference files, keep them
- Any non-pattern Python code in `app/`

### Verification
```bash
rg "bb_list_patterns|bb_match_patterns|bb_get_pattern|bb_compose_patterns" --type py
rg "pattern_intelligence|PatternIntelligence" --type py
# Both should return zero results after cleanup
```

---

## Task 2: Remove Vulnerability Evaluation (Hard Gates)

**SUPERSEDED:** Retain this section only as incident history. Do not remove,
disable, or downgrade the active `vuln-eval-2` lifecycle.

### What it is
An evaluation engine in `app/evaluation.py` that runs deterministic hard gates against every finding before allowing promotion/submission. Gates require baseline/modified artifact pairs, attacker-controlled input, security boundary crossing, etc.

### Why remove it
- Blocks all info-disclosure, misconfiguration, and enumeration findings
- All 4 confirmed findings from council.gov.sd are stuck in `NEEDS_VALIDATION`
- The gate logic assumes every vulnerability is IDOR/XSS/SQLi — wrong for most real discoveries
- URL path parameters and protocol commands aren't recognized as "attacker-controlled input"
- Scope resolution is broken for wildcard scopes (`*.council.gov.sd`)

### Reports documenting this
- `reports/vulnerability-evaluation-removal-report.md` — full analysis with gate failure logs, before/after comparison
- `reports/memory-escalation-combined-report.md` — Part 1B: removal scope

### Commits to revert
| Hash | Message |
|------|---------|
| `53db678` | `feat(evaluation): make pre-submission evaluation fully autonomous` |
| `69bf011` | `feat(evaluation): pre-submission vulnerability evaluation gate` |
| `652165d` | `fix(migrations): backfill evaluation columns` |

### What to do
**Recommended:** Set `EVALUATION_ENFORCEMENT=advisory` in config. Evaluations still record but never block promotion. This is the rollback mechanism documented in `04-delivery-plan.md` line 152.

**Alternative:** Delete `app/evaluation.py` entirely, remove the `VulnerabilityEvaluation` model from `app/models.py`, and remove the evaluation MCP tools (`bb_run_evaluation`, `bb_get_evaluation`, `bb_list_evaluations`) from `mcp_server.py`.

### Files to change
| File | Change |
|------|--------|
| `app/evaluation.py` | Delete or set all gates to advisory |
| `app/models.py:105-107` | Remove `VulnerabilityEvaluation` model if fully deleting |
| `app/migrations.py` | Keep migration (don't break existing DBs) |
| `app/routes/api.py` | Remove evaluation endpoints if fully deleting |
| `app/routes/findings.py:79` | Remove decision enum reference |
| `mcp_server.py` | Remove `bb_run_evaluation`, `bb_get_evaluation`, `bb_list_evaluations` if fully deleting |
| `tests/test_evaluations.py` | Delete or update |
| `tests/test_harness_behavior.py` | Remove evaluation assertions |

### Verification
```bash
python3 -c "from app import create_app; create_app()" 2>&1 | head -20
# Portal should start without errors
```

---

## Task 3: Build Auto-Scaling Memory System

### What it is
Replace the static Obsidian vault (mostly empty templates) with a session-extraction pipeline that automatically captures hunting knowledge and makes it available to future sessions.

### Why build it
- Current memory is a skeleton: 3,894 lines but lessons/failures/observations are all empty
- No extraction hook — knowledge from sessions is lost
- No per-technology specialization — Zimbra knowledge isn't separated from WordPress knowledge
- Pattern Intelligence was supposed to solve this but failed (see Task 1)
- Vulnerability Evaluation was supposed to gate quality but failed (see Task 2)

### Reports documenting this
- `reports/memory-escalation-combined-report.md` — Part 2: full architecture spec
- `reports/developer-agent-prompt.md` — this file, Task 3 section

### New directories to create
```
memory/
  technologies/
    zimbra/
      dead-ends.md              # CVEs that don't apply, paths that return 403
      effective-techniques.md   # What actually worked
      defensive-behaviors.md    # How the target responds to probing
      fingerprints.md           # Version formats, build timestamps, default paths
      false-positives.md        # Things that look like bugs but aren't
    wordpress/
      ...
    nginx/
      ...
  programs/
    council-gov-sd/
      council-gov-sd.md         # What worked, what didn't, what to try next
    nournet/
      nournet.md
    specialized-main/
      specialized-main.md
```

### Key feature: Session-end extraction hook

Add a **mandatory session-end extraction step** to every harness skill. Before ending a session, the agent must write:

1. **Dead ends** — What did you try that didn't work? Why?
2. **False positives** — What looked like a bug but wasn't?
3. **Techniques that worked** — What actually produced findings?
4. **Defensive patterns** — How did the target respond to testing?
5. **Technology fingerprints** — What version formats, default paths, or behaviors did you discover?
6. **Program notes** — What's unique about this target?

Write each to `memory/technologies/{tech}/` or `memory/programs/{slug}/`.

### Read path: Technology-first lookup

When starting a new session, the agent reads memory in this order:
1. **Program-specific memory** — what was tried before on this exact target
2. **Technology-specific memory** — what works/doesn't work for this tech stack
3. **General heuristics** — accumulated decision rules
4. **Dead ends** — what NOT to waste time on

This replaces Pattern Intelligence's "match at program load" with a targeted, relevant lookup that costs ~2-3K tokens instead of ~11-15K.

### Files to edit
| File | Change |
|------|--------|
| `.claude/skills/bb-huge/SKILL.md` | Add session-end extraction instructions |
| `.codex/skills/bb-huge/SKILL.md` | Same |
| `.opencode/skills/bb-huge/SKILL.md` | Same |
| `.claude/CLAUDE.md` | Add memory extraction directive |
| `.claude/rules/memory.md` | Update to reference new memory structure |
| `.codex/rules/memory.md` | Same |
| `.opencode/rules/memory.md` | Same |

### Pre-populated from council.gov.sd session

The following files already exist and should be used as templates:
- `memory/technologies/zimbra/dead-ends.md` — CVE-2024-45519, REST LFI, SOAP enumeration, default creds
- `memory/technologies/zimbra/effective-techniques.md` — freebusy enumeration, SMTP VRFY, build timestamp extraction
- `memory/technologies/zimbra/defensive-behaviors.md` — service shutdown pattern, admin console closure
- `memory/technologies/zimbra/fingerprints.md` — build timestamp format, port map, version detection
- `memory/technologies/zimbra/false-positives.md` — SMTP relay without EHLO, SOAP AUTH_FAILED
- `memory/programs/council-gov-sd/council-gov-sd.md` — attack surface, findings, what to try next

### Verification
```bash
# Memory files exist and are non-empty
wc -l memory/technologies/zimbra/*.md
wc -l memory/programs/council-gov-sd/*.md

# Index updated
grep -c "zimbra" memory/MEMORY.md
# Should return >0
```

---

## Task 4: Update MEMORY.md Index

### What to do
Update `memory/MEMORY.md` to include:
- New technology sections under Pattern Index (zimbra, etc.)
- New Programs section with links to program-specific memory
- Remove or mark as deprecated any pattern-intelligence references

### Current state
The index was partially updated in the previous session but needs cleanup after Tasks 1-3.

---

## Testing

After completing all tasks:

```bash
# Portal starts without errors
cd /data/Work/bb-huge
python3 -c "from app import create_app; create_app()" 2>&1 | head -20

# No broken imports
python3 -c "import app.patterns" 2>&1  # should fail after Task 1
python3 -c "import app.evaluation" 2>&1  # should still work (advisory mode)

# No leftover pattern references
rg "bb_list_patterns|bb_match_patterns|bb_get_pattern|bb_compose_patterns" --type py
rg "pattern_intelligence|PatternIntelligence" --type py

# Memory files exist
ls memory/technologies/zimbra/
ls memory/programs/council-gov-sd/

# Index updated
grep "zimbra" memory/MEMORY.md
```

---

## Related Reports (Read These)

| Report | What it covers |
|--------|---------------|
| `reports/pattern-intelligence-removal-report.md` | Full Pattern Intelligence analysis, commit list, token math, 3 removal options |
| `reports/vulnerability-evaluation-removal-report.md` | Full evaluation analysis, gate failure logs, before/after comparison |
| `reports/memory-escalation-combined-report.md` | Combined removal + upgrade spec, auto-scaling memory architecture |
| `reports/council-gov-sd-executive-report.md` | Client-facing findings report (reference for what the portal should produce) |
| `memory/inbox/harness-feedback/2026-09-15-pattern-intelligence-blackbox-gating.md` | Codex's independent pattern intelligence feedback |
| `memory/inbox/harness-feedback/2026-09-15-bb-save-context-double-wrap.md` | bb_save_context double-wrapping bug |
| `memory/inbox/harness-feedback/2026-09-14-finding-program-id-orphaning.md` | Finding program ID orphaning bug |
| `memory/inbox/harness-feedback/2026-09-14-hackerone-mcp-startup.md` | HackerOne MCP startup issue |

---

## What NOT to Do

- Don't build new features unless explicitly asked
- Don't refactor code that isn't related to the task
- Don't add comments explaining what you removed
- Don't create new configuration files unless the task needs them
- Don't touch the `memory/` markdown files in `technologies/` and `programs/` — they're already written
- Don't touch hunting skills (01-recon-osint, 09-web-security, etc.) — those are for hunting, not infrastructure
