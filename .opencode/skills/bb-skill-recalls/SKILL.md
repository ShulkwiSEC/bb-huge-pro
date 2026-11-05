---
name: bb-skill-recalls
description: >-
  Mandatory skill routing for bb-huge agents. Identifies the agent's current
  vuln/task class, then emits the Load directives for the 3-5 highest-priority
  skills covering that class. Loaded by every specialist alongside bb-huge.
  Source of truth: bb-huge/references/skills-recalls.md (auto-maintained by bb-skill-master).
---

# bb-skill-recalls

You have just loaded this skill. Execute the following protocol **before any other work**.

## Step 1 — Read the recall map

```
Read: .opencode/skills/bb-huge/references/skills-recalls.md
```

## Step 2 — Identify your class(es)

From your task packet or agent identity, determine which 1-3 classes from the
recall map apply to this session. Use the section headers as the class names.

Examples:
- xss-hunter → **XSS & Browser Execution**
- sqli / injection-hunter → **SQL & NoSQL Injection**, **Command & Code Injection**
- auth-hunter → **Authentication & Session**, **OAuth / OIDC / SSO**
- recon-agent → **Recon & Surface Mapping**, **Recon Tooling**
- chain-builder → all classes relevant to the chain's primitives
- hypothesis / observations → **bb-huge Portal & Workflow Core**

## Step 3 — Load the top skills for each class

For each identified class, load the top-3 priority skills from the table:

```
"""Load skill `<skill-name>`"""
```

**Speed mode (single class, tight budget):** load top-2 only.  
**Deep mode (chain building, broad surface):** load all listed for each class.

Do NOT load skills that are already loaded (bb-huge, bb-cli are always pre-loaded).

## Step 4 — Proceed

Continue with your task. The loaded skills now provide deep technique knowledge
for your class. Refer to them for exact payloads, bypass patterns, and methodology.

## Hygiene rule

If you use a technique not covered by any loaded skill, note it in your handoff
as: `SKILL GAP: <technique description>`. bb-skill-master reads these gaps and
creates or improves skills after the session.
