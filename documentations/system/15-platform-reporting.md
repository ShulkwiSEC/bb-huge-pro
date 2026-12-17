---
title: "15 — Platform-specific report rules"
tags:
  - Reports
  - Policy & Scope
---

# 15 — Platform-specific report rules

bb-huge keeps finding evidence platform-neutral until the report-writing stage.
The `report-writer` then applies the destination platform's syntax, fields,
severity model, attachment flow, and submission safety rules. Program policy
always overrides a platform default.

## Where the rules live

`.opencode/` is the only hand-authored provider harness:

- `.opencode/rules/reporting.md` — shared validation and completion gates.
- `.opencode/agents/report-writer.md` — specialist workflow and platform routing.
- `.opencode/references/report-style-<platform>.*` — exact platform format,
  limits, metadata, attachments, and submission procedure.
- `memory/platforms/<platform>.md` — durable facts and operational caveats
  retrieved in later sessions.

Never hand-edit `.opencode/` or `.opencode/`. After changing `.opencode/`, run:

```bash
python3 scripts/sync_harness.py
python3 scripts/sync_opencode_harness.py --check
python3 scripts/sync_opencode_harness.py --check
```

opencode reads the canonical files. opencode receives generated native rules and
roles. OpenCode receives generated rules and agents. This keeps the behavioral
contract identical while preserving each provider's native format.

## What varies by platform

Record these facts before adding or changing a platform:

1. **Body syntax:** Markdown, HTML/rich text, plain text, or structured fields.
2. **Field mapping:** title, summary, reproduction, impact, remediation,
   affected asset, vulnerability type, CWE, CVSS, and references.
3. **Severity ownership:** researcher-selected, calculated, taxonomy-derived,
   or assigned only by platform triage.
4. **Attachments:** upload endpoint/tool, accepted types and limits, returned ID
   shape, and how IDs enter the report payload.
5. **Submission lifecycle:** draft/edit/withdraw support and whether submission
   is reversible.
6. **Program overrides:** mandatory PoC, forbidden testing, report limits,
   vulnerability taxonomy, or platform-specific legal acknowledgements.

Do not infer unsupported fields. If a platform has no severity input, put the
evidence-backed score in the supported report body and document that the badge
is platform-owned.

## Current examples

### Bugbounty.sa

- Quill stores restricted HTML; raw Markdown renders literally.
- Authors write Markdown locally, then `bbsa` converts each body field to HTML.
- The API has no severity input. CVSS vector and severity belong in Summary;
  `Unspecified` remains until platform triage assigns the badge.
- Drafts record PoC/evidence paths with repeatable `--attach`. Files upload only
  during an explicitly authorized push, and returned IDs enter `attachments`.
- Submission is irreversible for researchers. Draft, show, and dry-run first;
  never push without explicit operator authorization.

Canonical detail: `.opencode/references/report-style-bugbountysa.txt` and
`memory/platforms/bugbountysa.md`.

### HackerOne

- Markdown is native.
- CWE/CVSS use supported structured fields when available.
- The report body follows `.opencode/references/report-style-hackerone.md`.

## Adding a new platform

> Full operational runbook (report reference + MCP/tooling wiring across all three
> harnesses + platform-aware workspace generator + migrating existing workspaces +
> validation + gotchas): **`17-adding-a-platform.md`**. The steps below are the
> reporting-reference subset.

1. Verify current behavior from official documentation or observed requests;
   save reusable facts in `memory/platforms/<platform>.md`.
2. Add `.opencode/references/report-style-<platform>.md` with a copy-ready
   template, supported syntax, field limits, severity ownership, attachments,
   and submission lifecycle.
3. Add the platform route and minimum completion gate to
   `.opencode/rules/reporting.md`.
4. Add the specialist procedure to `.opencode/agents/report-writer.md`. Keep
   transport or conversion logic in the platform client, not agent prose.
5. If tooling is required, implement draft/preview first and keep external
   submission behind explicit operator approval. Test payload conversion,
   attachments, failure ordering, and no-send dry-run behavior.
6. Regenerate opencode and OpenCode, rebuild memory, and verify:

```bash
python3 scripts/sync_harness.py
python3 scripts/sync_opencode_harness.py --check
python3 scripts/sync_opencode_harness.py --check
./memory/rebuild.sh
git diff --check
```

## Completion gate

A platform integration is complete only when a fresh provider session can:

- select the correct platform from program evidence;
- produce a copy-ready body in supported syntax;
- populate only fields the platform accepts;
- state who owns severity;
- include the executed PoC and minimum sanitized verification evidence;
- preview the exact outgoing payload without sending it; and
- stop before external submission unless the operator explicitly authorizes it.
