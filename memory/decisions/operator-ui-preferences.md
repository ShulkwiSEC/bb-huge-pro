---
type: decision
tags: [ui, ux, frontend, operator-preferences]
status: active
---

# Operator UI preferences

The operator prefers compact, information-dense interfaces with restrained typography and controls. Data-heavy content must receive enough width, and every dynamic value must handle long content without escaping its component.

Pages should be composed from several focused files rather than a monolithic template. Shared application controls belong in the base layout. Titles and subtitles must explain purpose or action; decorative or repeated labels should be removed.

Collapsed navigation must remain useful rather than becoming an empty rail. Preserve compact access to primary navigation, recent findings, active programs, and footer actions with accessible tooltips. Normal pages should reclaim released width, while full-viewport workspaces must remain clear of any visible rail.

Reading documents (exported reports, writeups) are the exception to restrained typography: the operator prefers several fonts, sizes, and colours on one page there. See [[report-export-typography]].

Implementation checklist and exact defaults live in `.opencode/rules/operator-ui-preferences.md`, which is mirrored to the opencode and OpenCode harnesses.

Related: [[repo-architecture]], [[knowledge-capture]], [[decisions]].
