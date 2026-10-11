# Bugcrowd — Report Style (Markdown IS supported; VRT drives severity)

Markdown renders on Bugcrowd — use it. Severity is not free-form: it is the **VRT**
(Vulnerability Rating Taxonomy) category you pick, which maps to a **P1–P5** priority.
Read the full worked model in `report-example-bugbountysa.md` for the quality bar
(impact-first, exact request/response, executed PoC, root-cause fix) and reshape it
into Bugcrowd's fields below.

## Title format
`[Vuln type] in [component] allows [impact]`
Bugcrowd's own example: `Remote File Inclusion in Resume Upload Form allows remote
code execution.` Descriptive and concise — it drives triage and duplicate checks.

## Submission form — map your content into these fields
- **Summary Title** — the title above.
- **Target** — pick the exact in-scope asset from the dropdown. An **out-of-scope
  target costs a -1 point adjustment** — never guess; use "Other" only when truly absent.
- **Technical Severity** — the **VRT category picker** (typeahead). The VRT suggests a
  P-rating but it "is not guaranteed." Pick the *most specific accurate* node; when
  nothing fits, fall back to `Server Security Misconfiguration > Other`. Never pick a
  wrong-but-higher node — triagers reassign and flag misrepresentation.
- **Vulnerability Details** — the body, **max 25,000 characters**, structured as:
  `Overview → Walkthrough and PoC → Vulnerability Evidence → Demonstrated Impact`.
  Remediation goes inside this body (there is no separate remediation field).
- **Attachments** — up to 20 files, <400 MB each; inline embedded images
  (JPEG/GIF/PNG) ≤50 MB. Body must stand alone without them.

**Hard rule: you cannot edit a submission after it is reported** (it autosaves as a
draft until then). Get it right before you submit.

## Body template (official templates: github.com/bugcrowd/templates)
```
## Overview
[FEATURE CONTEXT: what the feature does, who uses it, what data it handles].
[VULN TYPE] in [COMPONENT] in [APPLICATION] allows [ATTACKER] to [IMPACT].
Severity: P2 (High). VRT: <exact VRT path>. CVSS:3.1/AV:N/... = <score>.

## Business Impact
Who is affected, what changes for an attacker, why it is more than informational.

## Steps to Reproduce
1. ...
2. ...

## Proof of Concept
Exact request/response in fenced code blocks; executed PoC script + real output.

## Demonstrated Impact
What the PoC actually proved on the in-scope asset. No theoretical inflation.

## Remediation
Root-cause fix + a validation step.
```

## Severity: VRT → P1–P5
- P1 Critical, P2 Severe/High, P3 Moderate, P4 Low, P5 Informational
  (P5 is accepted but non-rewardable).
- Many VRT entries are **"Varies"** (context-dependent) — e.g. IDOR ranges P4→P1 by
  what the vulnerable function does. The VRT ships CVSS v3/v4 and CWE mappings.
- **Severity override:** when the VRT default underrates real impact, keep the correct
  VRT *type* but request a higher severity in a **severity-request paragraph as the
  first body section**, citing the concrete impact axes / program Focus Areas. Argue it
  through the Crowdcontrol comments if triage disagrees — that is the official channel.

## Markdown & mechanics
- Toolbar officially advertises bold, italic, blockquotes, links, bulleted/numbered
  lists, and code. Triple-backtick fenced code blocks are standard in practice.
  **Tables and language syntax-highlighting are UNVERIFIED in official docs** — prefer
  fenced code + lists over tables to be safe.
- Inline images embed via drag/drop/paste (≤50 MB).

## Rejection / close states to design against
- **Out of Scope** — not in the brief's scope criteria (and the -1 penalty).
- **Not Reproducible** — triage can't reproduce from your steps. Write for a stranger.
- **Not Applicable** — doesn't apply to the target.
- **Informational** — accepted business risk / no real impact.
- **Duplicate** — pre-empt with a specific in-scope-impact justification.

## Tooling (read-only intel; never auto-submit)
- **Official API (the reliable path):** base `https://api.bugcrowd.com`, auth header
  `Authorization: Token {username}:{password}`, `Accept: application/vnd.bugcrowd+json`,
  version pinned via `Bugcrowd-Version`; **60 req/min per IP**. Tokens: profile → API
  Credentials. No official CLI.
- **No official MCP exists.** We vendor the community read-only `0x1337c0d3/Bugcrowd-MCP`
  (auth `BUGCROWD_API_USERNAME`/`BUGCROWD_API_PASSWORD`). It is **wired into all three
  harnesses, disabled by default**. To enable: run `scripts/setup_platform_mcps.sh`
  (clones it under `mcp_servers/bugcrowd-mcp/`), set the two vars in `.env`, then flip
  `enabled:true` in `.mcp.json` / `.opencode/opencode.json` and uncomment the
  `[mcp_servers.bugcrowd]` block in `.codex/config.toml`. The launcher
  (`scripts/run_platform_mcp.py bugcrowd`) pins the mcp-v1 SDK the repo actually imports.
- Prior art to mine, not copy: `elementalsouls/Claude-BugHunter` →
  `skills/bugcrowd-reporting/SKILL.md` (VRT selection, severity override, OOS rebuttals)
  and the official `bugcrowd/templates` repo.

## Operator gate
bb-huge prepares submission-ready reports; it never submits externally on its own.
Snapshot with `bb_create_draft`, rewrite the finding to Bugcrowd's fields, set
`status=confirmed`. External submission and follow-up always require operator approval.
