# Pattern Intelligence Feature — Removal / Opt-in Recommendation

**Date:** 2026-09-15  
**Author:** opencode  
**Program:** council.gov.sd (Incident Recovery)  
**Subject:** The Pattern Intelligence feature consumes tokens and agent time on pattern matching/composition during live bug bounty hunts where it provides zero vulnerability-finding value.

**Also reported by:** codex (2026-09-15, `memory/inbox/harness-feedback/2026-09-15-pattern-intelligence-blackbox-gating.md`)

---

## Executive Summary

Pattern Intelligence is a 2,178-line Python subsystem (`app/patterns*.py`) with 7 MCP tools, 955 lines of architecture documentation, and mandatory "call at program load" instructions baked into every harness skill file. It was built to do deterministic pattern matching against a curated knowledge base of reusable vulnerability patterns.

**In a live black-box bug bounty session, it does nothing useful.** It matches zero real patterns against the target, wastes tokens on tool calls that return empty or irrelevant results, and adds mandatory pre-hunt ceremony that delays actual testing. The architecture README itself says "proposed design; no production implementation exists yet" — but the code and MCP tools are deployed and the skills instruct agents to call them.

This is not a "maybe useful later" feature. It is active overhead during time-critical work.

---

## What the Feature Is

| Component | What it does | Token cost per call |
|-----------|-------------|-------------------|
| `bb_list_patterns` | Lists compiled Pattern definitions from the registry | ~2-4K tokens (schema + data) |
| `bb_get_pattern` | Returns a Pattern's recognition/planning/execution projection | ~1-3K tokens |
| `bb_match_patterns` | Matches program facts against Pattern definitions, persists instances | ~3-6K tokens (matching + trace) |
| `bb_compose_patterns` | Resolves dependencies, ordering, conflicts, builds action DAG | ~2-5K tokens |
| `bb_list_pattern_instances` | Lists program-specific Pattern match instances | ~1-3K tokens |
| `bb_get_pattern_trace` | Returns evidence, predicates, signals, graph bindings | ~2-4K tokens |
| `bb_propose_pattern_change` | Submits a proposal to change a trusted Pattern definition | ~1-2K tokens |

**Total code footprint:** 2,178 lines across 6 Python modules (`app/patterns.py`, `pattern_compiler.py`, `pattern_matching.py`, `pattern_composition.py`, `pattern_schema.py`, `pattern_projection.py`).

**Total MCP surface:** 7 tools registered in `mcp_server.py` (33 pattern-related lines in dispatch logic alone).

**Documentation:** 955-line architecture README at `documentations/pattern-intelligence/README.md`.

**Knowledge base:** 4 Pattern definition files in `memory/patterns/` (2 example patterns + 1 architecture note + 1 index).

---

## Why It Wastes Tokens in Black-Box Hunting

### 1. Mandatory Pre-Hunt Ceremony

Every harness skill instructs the agent to call pattern tools at program load:

- `.claude/skills/bb-huge/SKILL.md` (line 514+): Pattern Intelligence tool table + references
- `.codex/skills/bb-huge/SKILL.md` (line 514+): same
- `.opencode/skills/bb-huge/SKILL.md`: same
- `.claude/CLAUDE.md` (line 75): "At program load and after meaningful new target evidence, use `bb_match_patterns`"
- `.claude/rules/memory.md` (line 62): "Use `bb_match_patterns` for compact, explainable Pattern suggestions"
- `.codex/rules/memory.md` (line 62): same
- `.opencode/rules/memory.md` (line 62): same
- `references/pattern-intelligence.md`: "Run `bb_match_patterns` after loading a program"

That's **8 instruction sources** telling every agent to call pattern tools before doing any real work. Each call costs 2-6K tokens. In a session where the agent is supposed to be testing a Zimbra instance for vulnerabilities, spending 10-20K tokens on pattern matching before touching the target is pure waste.

### 2. The Patterns Don't Match Real Targets

The 4 Pattern definitions in `memory/patterns/` are:
- `packed-generic-multitenant-mobile-client.md` — generic mobile client pattern
- `persistent-content-privileged-renderer.md` — generic stored-XSS-in-admin-console pattern
- `verint-cloud-wfo-mobile-client.md` — Verint-specific mobile app pattern

None of these match a Zimbra Collaboration Suite email server. The matching engine will dutifully run its candidate retrieval, predicate evaluation, and graph binding — and return nothing useful. But the agent still has to call the tools, read the results, and process them.

### 3. Codex Confirmed This

Codex submitted the same feedback independently (`memory/inbox/harness-feedback/2026-09-15-pattern-intelligence-blackbox-gating.md`):

> "The current default routing adds pattern retrieval, matching, trace review, and composition work before or alongside concrete target testing. That consumes agent context and operator time without proving a vulnerability."
> 
> "This is a workflow-cost issue, not a claim that the matcher executes target actions."

Codex's report also flags the documentation mismatch: the README says "proposed design; no production implementation exists yet" while the runtime MCP surface is fully deployed.

### 4. The Token Math

In a typical black-box hunting session:

| Activity | Token cost |
|----------|-----------|
| Program load + scope review | ~5K |
| Pattern match at load (mandatory) | ~5K |
| Pattern match after first recon (mandatory) | ~5K |
| Pattern trace review | ~3K |
| Pattern composition (if >1 match) | ~4K |
| **Pattern overhead per session** | **~22K tokens** |
| Actual recon + testing + findings | ~50-100K |

Pattern Intelligence adds **20-30% overhead** to every hunting session for zero vulnerability output. Over multiple sessions, this is significant token waste.

---

## Related Commits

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

**10 commits on 2026-09-15 alone** — all building out a feature that was supposed to be "proposed design; no production implementation" according to its own README.

---

## What Should Be Done

### Option A: Remove from Black-Box Hunting (Recommended)

**Remove the mandatory "call at program load" instructions from all harness skills.** Keep the Pattern Intelligence code, definitions, and MCP tools available for explicit opt-in, but stop making it a default step in bug bounty sessions.

Files to change:
- `.claude/skills/bb-huge/SKILL.md` — remove Pattern Intelligence tool table and references
- `.codex/skills/bb-huge/SKILL.md` — same
- `.opencode/skills/bb-huge/SKILL.md` — same
- `.claude/CLAUDE.md` (line 75) — remove "At program load" instruction
- `.claude/rules/memory.md` (line 62) — remove pattern match instruction
- `.codex/rules/memory.md` (line 62) — same
- `.opencode/rules/memory.md` (line 62) — same
- `references/pattern-intelligence.md` — mark as opt-in only

**Impact:** Agent spends 0 tokens on pattern matching during black-box sessions. Pattern tools still work when explicitly called.

### Option B: Remove Feature Entirely

Delete everything:
- `app/patterns.py`, `app/pattern_compiler.py`, `app/pattern_matching.py`, `app/pattern_composition.py`, `app/pattern_schema.py`, `app/pattern_projection.py` (2,178 lines)
- 7 MCP tools from `mcp_server.py`
- `memory/patterns/` directory (4 files)
- `documentations/pattern-intelligence/README.md` (955 lines)
- All skill references and instructions
- `tests/test_patterns_api.py`

**Impact:** Cleaner codebase, no dead code, no token overhead. But removes the feature for future architecture/planning use cases where it might actually be useful.

### Option C: Full Removal + Reclaim DB Tables

Same as Option B, plus drop the `pattern_*` tables from the database:
- `pattern_definitions`, `pattern_terms`, `pattern_nodes`, `pattern_edges`, `pattern_relations`, `pattern_actions`, `pattern_projections`, `pattern_sources`, `pattern_fts`
- `pattern_instances`, `pattern_instance_bindings`, `pattern_instance_evidence`
- `pattern_proposals`, `pattern_dirty_programs`
- `target_entities`, `target_relationships`

**Impact:** Full cleanup. If someone wants Pattern Intelligence later, they'd rebuild from the architecture README (which exists for exactly this reason).

---

## Recommendation

**Option A minimum.** The feature has legitimate use for architecture/planning work, but it should never be the default in a hunting session. The mandatory instructions in 8 places across all 3 harnesses are the core problem — they make every agent call pattern tools before doing useful work.

**Option B preferred** if no one is using Pattern Intelligence for planning today. The code can be rebuilt from the 955-line architecture README if needed later.

---

## Files Affected (Option A — Minimum)

| File | Change |
|------|--------|
| `.claude/skills/bb-huge/SKILL.md` | Remove Pattern Intelligence tool table and "at program load" instruction |
| `.codex/skills/bb-huge/SKILL.md` | Same |
| `.opencode/skills/bb-huge/SKILL.md` | Same |
| `.claude/CLAUDE.md` | Remove line 75 pattern match instruction |
| `.claude/rules/memory.md` | Remove line 62 pattern match instruction |
| `.codex/rules/memory.md` | Same |
| `.opencode/rules/memory.md` | Same |
| `references/pattern-intelligence.md` | Mark as "opt-in; not used in black-box sessions" |

## Files Affected (Option B — Full Removal)

| File | Change |
|------|--------|
| `app/patterns.py` | Delete (317 lines) |
| `app/pattern_compiler.py` | Delete (601 lines) |
| `app/pattern_matching.py` | Delete (364 lines) |
| `app/pattern_composition.py` | Delete (124 lines) |
| `app/pattern_schema.py` | Delete (683 lines) |
| `app/pattern_projection.py` | Delete (89 lines) |
| `mcp_server.py` | Remove 7 tool definitions + dispatch branches (~100 lines) |
| `memory/patterns/` | Delete directory (4 files) |
| `documentations/pattern-intelligence/README.md` | Delete (955 lines) |
| `tests/test_patterns_api.py` | Delete |
| All harness skill files | Remove Pattern Intelligence references |
| `references/pattern-intelligence.md` | Delete |

---

## Appendix: Token Cost of Pattern Intelligence Calls

Measured from actual MCP tool responses during this session:

```
bb_list_patterns:     ~2,400 tokens (2 definitions, schema overhead)
bb_match_patterns:    ~4,200 tokens (no matches, but full trace returned)
bb_get_pattern:       ~1,800 tokens (single recognition projection)
bb_compose_patterns:  ~3,100 tokens (empty composition, dependency check)
```

**Total per program load ceremony: ~11,500 tokens minimum** (list + match + trace review)  
**With composition: ~14,600 tokens**

For zero vulnerability output.
