---
name: bb-skill-master
description: Dispatch the bb-skill-master agent to search, create, review, improve, or index skills in the bb-huge skill library. Use when a technique has no skill coverage (SKILL GAP), after a session for review, or to regenerate the recall map.
tags: [skill-lifecycle, skill-management, bb-huge, recall-map]
domain: cybersecurity
---

# bb-skill-master

Skill lifecycle manager for the bb-huge workspace. Dispatched as a subagent — do not inline its work.

## When to dispatch

| Trigger | Mode |
|---|---|
| "No skill covers this technique" / `SKILL GAP` note | `SEARCH` then `CREATE` |
| Post-session: skills were loaded but technique diverged | `REVIEW` |
| New skill added to `.opencode/skills/` | `INDEX` |
| Specific improvement approved for a named skill | `IMPROVE` |
| "What skills exist for X?" | `SEARCH` |

## How to dispatch

Via Task tool, `subagent_type: bb-skill-master`, with a packet containing:

```
mode: SEARCH | CREATE | REVIEW | INDEX | IMPROVE
class: <vuln/task class if known>
skill_gaps: [list of SKILL GAP notes from this session]
skills_loaded: [skills that were loaded this session — for REVIEW]
execution_summary: <what techniques were actually used — for REVIEW>
skill_name: <target skill — for IMPROVE>
change: <exact edit to apply — for IMPROVE>
```

## Modes at a glance

**SEARCH** — finds top 3-5 skills for a class from `.bb-huge-skills-recalls.md` or full glob scan.

**CREATE** — researches and writes a new `.opencode/skills/<name>/SKILL.md` for an uncovered technique. Triggers INDEX after.

**REVIEW** — compares skill instructions vs. actual execution; edits on divergence only. No change if no divergence.

**INDEX** — runs `python3 .opencode/skills/bb-huge/scripts/gen-skill-recalls.py` to regenerate `.bb-huge-skills-recalls.md`. Use after CREATE or when skills are added.

**IMPROVE** — applies a caller-specified surgical edit to a named skill; validates the file; runs incremental INDEX if ranking changes.

## Post-session pattern

```
bb-skill-master REVIEW:
  skills_loaded: [xss-hunter, hunt-xss, csrf-hunter]
  execution_summary: "Found reflected XSS via postMessage sink; CSRF on /api/transfer bypassed via null origin"
  skill_gaps: ["SKILL GAP: postMessage origin validation bypass pattern not covered"]
→ Improves hunt-xss with postMessage bypass steps
→ Creates new skill for the gap
→ Runs INDEX to update recall map
```
