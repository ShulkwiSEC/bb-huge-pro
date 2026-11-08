---
name: report-writing
description: Bug-bounty report writing with evidence-backed content, free-form structure, adaptive Markdown, and platform-specific requirements. Validation remains owned by the lifecycle; this skill owns the written report.
sources: community, operator_experience
---

# Report writing

Write for the specific finding and the human triager. The lifecycle guarantees evidence coverage; no universal section order, heading set, title formula, or prose template is required.

## Non-negotiable content

1. Make only claims the evidence proves; replace theoretical language with the demonstrated result or clearly label the uncertainty.
2. Give enough feature context to understand the security boundary: purpose, users, data, and auth state. Put it wherever it makes the report easiest to understand.
3. Use a concrete title that identifies the weakness, affected surface, and demonstrated impact without forcing one sentence formula.
4. Include the profile-appropriate PoC and real output. A runnable script is expected only when it is the genuine reproduction mechanism; a `.http` transcript alone does not replace executable proof for an executable HTTP path.
5. Use distinct controlled identities when the claim crosses users, roles, or tenants; do not force two accounts on findings that do not depend on an identity boundary.

## Loading strategy

Always load:

- `core/rules.md` for content and evidence requirements.
- `core/checklist.md` before finalizing.
- `references/creative-markdown.md` as the one adaptive Markdown authoring guide.
- `references/example-good-report-template.md` as the canonical gold-standard template for writeup format, visual layout, and presentation.

Then load only the target platform's `references/report-style-<platform>.*` file from this provider's harness. Those files are requirements insurance: submission fields, limits, taxonomies, renderer compatibility, and operator gates. They are not report templates.

Load `reference/cvss.md`, `reference/severity.md`, or `core/tone.md` only when the finding needs them.

## Related skills

- `triage-validation` owns the validation gates before drafting.
- `evidence-hygiene` owns screenshot/HAR redaction.
- `bb-methodology` routes validated findings here for report preparation.

Choose the structure, section names, ordering, and Markdown devices that make this finding clearest. A short linear report, comparison table, evidence tabs, diagram, or another shape may all be correct.
