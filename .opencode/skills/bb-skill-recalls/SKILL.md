---
name: bb-skill-recalls
description: Mandatory skill routing for bb-huge agents. Reads .bb-huge-skills-recalls.md, identifies the current vuln/task class, then uses Read tool to load the top 2-5 deep skills for that class.
---

# bb-skill-recalls

You have just loaded this skill. Execute the following protocol **before any other work**.

## Step 1 — Read the recall map

Use the Read tool. From a program workspace (CWD = `programs/<slug>/`):

```
Read: agent-modules/SKILLS_RECALLS.md
```

From workspace root (CWD = `/data/Work/bb-huge/`):

```
Read: .bb-huge-skills-recalls.md
```

Both resolve to the same file.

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

## Step 3 — Read the top skills for each class

For each identified class, use the Read tool on the top-3 SKILL.md files from the table:

```
Read: .opencode/skills/<skill-name>/SKILL.md
```

**Speed mode (single class, tight budget):** read top-2 only.  
**Deep mode (chain building, broad surface):** read all listed for each class.

Do NOT re-read skills already loaded at init (bb-huge, bb-cli are pre-loaded).

After reading, incorporate the payloads, methodology, and bypass patterns into your execution plan.

## Step 4 — Proceed

Continue with your task. The loaded skills now provide deep technique knowledge
for your class. Refer to them for exact payloads, bypass patterns, and methodology.

## Hygiene rule

If you use a technique not covered by any loaded skill, note it in your handoff
as: `SKILL GAP: <technique description>`. bb-skill-master reads these gaps and
creates or improves skills after the session.
