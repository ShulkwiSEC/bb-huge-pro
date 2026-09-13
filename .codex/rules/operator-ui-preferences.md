# Operator UI preferences

Apply these preferences to frontend work unless the operator explicitly asks otherwise:

- Split pages into several focused components in separate files, develop them independently, and assemble them in a small main template. Reuse shared shell components from the base layout.
- Prefer compact controls, restrained typography, clear spacing, and information-dense layouts. Do not use oversized header buttons or decorative text that consumes working space.
- Give data-heavy content enough width. Use grids, panels, or responsive stacking instead of forcing tables, long titles, evidence, or configuration into narrow sidebars.
- Every dynamic string must be safe with unusually long content. Constrain grid children, wrap prose and identifiers where readable, and use ellipsis plus an accessible full-value tooltip when truncation is appropriate.
- Keep headings and descriptions only when they help users understand purpose or next action. Remove repeated labels and decorative subtitles; write concise, task-oriented descriptions instead.
- Put application-wide controls in the shared base layout, not a page-specific header. Controls need visible meaning or a clear tooltip, an accessible name, keyboard access, and state attributes where applicable.
- A collapsed desktop sidebar must remain useful: show primary navigation, compact recent findings and active programs, and footer actions with recognizable icons and tooltips. Do not leave a large rail containing only its expand trigger.
- When the sidebar collapses, normal pages should reclaim the released width. Pages with full-viewport workspaces must still be offset from any visible compact rail so content never renders underneath it.
- Reading documents (exported HTML reports, writeups) use expressive mixed typography: several typefaces, sizes, and colours on one page (display serif headings, grotesk labels, sans body, mono code). Keep the working app itself compact and restrained. Reference: `documentations/system/16-report-export.md`.
- Verify desktop, narrow desktop, and mobile behavior, including overflow, long-content edge cases, active states, and the ability to restore collapsed navigation.
