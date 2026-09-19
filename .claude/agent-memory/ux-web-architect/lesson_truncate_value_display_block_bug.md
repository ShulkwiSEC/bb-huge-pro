---
name: lesson-truncate-value-display-block-bug
description: the shared .truncate-value CSS class set display:block on elements used exclusively as <td>, which silently broke table-cell layout (columns stacked instead of sitting side by side) at narrow/mobile widths — fixed 2026-09-19, commit adfb2f3.
metadata:
  type: project
---

`.truncate-value` (defined in `app/templates/programs/detail.html`, used only on `<td class="truncate-value">`
inside `app/templates/programs/tabs/_recon_nav.html`'s row macros) had `display:block` alongside the
expected `overflow:hidden; text-overflow:ellipsis; white-space:nowrap`. A `<td>` with `display:block`
gets pulled out of table-cell layout: the browser generates an anonymous wrapper and stacks that cell
and any sibling non-cell-display children vertically instead of side by side. At desktop widths with
few columns this was easy to miss (row just looked slightly taller); at mobile/narrow-desktop widths
it visibly broke — e.g. an endpoint row's Asset and Path columns rendered as two stacked lines instead
of two columns, with row height roughly 2x normal (measured 72px vs 34px via
`getBoundingClientRect()`/`getComputedStyle().display`).

**Why:** Found while adding sort/filter/pagination to recon-data tables and verifying at mobile width
per `.claude/rules/operator-ui-preferences.md` — the bug pre-dated that work (same class, unchanged
row macros) but sat directly in the surface being touched, so it was in-scope to fix rather than ship
around.

**How to apply:** The fix was simply dropping `display:block` from `.truncate-value` — a `<td>` is
already `display:table-cell` by default, and `text-overflow:ellipsis` + `overflow:hidden` +
`white-space:nowrap` work fine on that default display value combined with the existing
`.recon-table .truncate-value{max-width:280px}` cap. If a future page needs `.truncate-value` on a
non-`<td>` element (a `<span>`/`<div>` inside a flex row, say), that context needs its own
`display:block`/`inline-block`, not a shared rule assuming `<td>`. Grep `truncate-value` usage before
reusing this class elsewhere to confirm which case applies.
