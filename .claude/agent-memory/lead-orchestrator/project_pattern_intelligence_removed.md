---
name: project_pattern_intelligence_removed
description: Pattern Intelligence subsystem was fully removed 2026-09-15; do not use bb_match_patterns et al.
metadata: 
  node_type: memory
  type: project
  originSessionId: 95334230-ec19-4060-9782-cc4a27733a7a
  modified: 2026-09-15T14:49:45.320Z
---

Pattern Intelligence (the `bb_*_pattern*` MCP tools, `app/pattern*.py`, deterministic
matching/composition) was **fully removed** 2026-09-15 (commit b72cb46) on the hunt agent's
report: it burned ~14–20K tokens/session on "match at program load" ceremony that returned nothing
useful against real targets, and its own README said "proposed design; no production implementation."

**Do not** call `bb_match_patterns` / `bb_list_patterns` / `bb_get_pattern*` / `bb_compose_patterns`
/ `bb_propose_pattern_change` — the tools, routes, and modules no longer exist.

Replaced by a technology-first memory read at program load + mandatory session-end extraction (see
`.claude/rules/memory.md` §Discipline and the Memory-first lookup section in SKILL.md). Knowledge
lives in `memory/technologies/<tech>/` (shared, committed, auto-indexed by `build_memory_index.py`)
and `memory/programs/<slug>/` (private, git-ignored).

**Intentionally kept:** the `pattern_*` / `TargetEntity` / `TargetRelationship` DB models + their
migrations (harmless empty tables — dropping them risks migration breakage) and the `memory/patterns/`
markdown notes. A clean `git revert b72cb46` restores everything. Related: [[project_vulnerability_evaluation]].
