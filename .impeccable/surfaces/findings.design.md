---
name: bb-huge findings
description: Scoped findings table extension of the existing portal.
colors:
  bg: "#07070d"
  bg2: "#0d0d18"
  bg3: "#14141f"
  border: "#1c1c2b"
  border2: "#282838"
  text: "#e8e8f2"
  muted: "#6b6b8a"
  accent: "#7c6af5"
  accent2: "#a898ff"
  critical: "#ff4060"
  high: "#ff8c38"
  medium: "#ffc942"
  low: "#5ab4ff"
  info: "#666680"
typography:
  title:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "27px"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "-.025em"
  body:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "12px"
    lineHeight: 1.5
  label:
    fontSize: "10px"
    fontWeight: 500
  target:
    fontFamily: "'JetBrains Mono', 'SFMono-Regular', Consolas, monospace"
    fontSize: "11px"
rounded:
  field: "7px"
  trigger: "8px"
  surface: "12px"
  pill: "999px"
spacing:
  tight: "6px"
  control: "8px"
  panel: "16px"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    rounded: "{rounded.field}"
    padding: "10px 16px"
  button-ghost:
    textColor: "{colors.muted}"
    rounded: "{rounded.field}"
  popover:
    backgroundColor: "{colors.bg3}"
    rounded: "{rounded.surface}"
    padding: "{spacing.panel}"
---

# Design System: bb-huge findings

## Overview

**Creative North Star: "Existing portal findings table"**

This is a scoped record of `/findings`, not a replacement portal identity. It retains the established dark surfaces, Inter, purple accents and semantic severity colors. The table supports investigation, evaluation and bulk changes using durable portal records.

**Key Characteristics:**
- Real count views and compact native filter popovers.
- Roomy rows with dotted semantic pills and a purple selection strip.
- A floating action toolbar shown only while rows are selected.

## Colors

All colors derive from the existing variables in `app/templates/base.html`; the frontmatter records their current values, not new theme definitions.

### Primary
- **Accent / Accent2:** action fill, active views, focus outlines, evaluation links and selection feedback.

### Secondary
- **Critical / High / Medium / Low / Info:** preserve existing severity and status semantics. CVSS uses critical at 9, high at 7, medium at 4 and low below 4. Stale evaluations use Medium; informational and neutral status text mix existing tokens with Text for readability.

### Neutral
- **Bg / Bg2 / Bg3:** page, table/control and raised-panel backgrounds.
- **Border / Border2:** row divisions, frames and interactive boundaries.
- **Text / Muted:** primary reading and secondary metadata. Secondary text uses `color-mix` with Text rather than adding palette entries.

**The Existing Palette Rule.** Derive surface states from incumbent variables; do not redefine the global palette for this page.

## Typography

Inter carries headings, controls and table text; JetBrains Mono and its existing fallbacks carry targets. The hierarchy uses a compact title, readable finding titles and quieter metadata rather than display typography. Heading size becomes 23px below 700px. Finding titles use 600 weight and 1.55 line height; table headers and metadata use the Label scale, with 11–13px intermediate control and supporting text. Counts, dates and CVSS use tabular numerals.

## Layout

The first viewport orders heading/Add Finding, horizontally scrolling count views, search/filter controls, result count and table. Controls wrap below 1200px; below 700px search and Search lead, filters wrap beneath, and popovers use bounded fixed positioning. At the reference sizes (1600×1000 and 390×844), the inherited shell remains authoritative.

The table keeps a minimum width of 1110px inside its own focusable horizontal-scroll region. Its frame clips corners; scrolling belongs to the table and view strip, not the whole page. Rows use 19px vertical and 15px horizontal cell padding. The page reserves bottom space for selection actions. The toolbar stays within the viewport; below 700px actions form three columns, with Export spanning two columns.

## Elevation & Depth

The table stays flat, separated by tonal layering and borders. Popovers and the fixed toolbar use diffuse shadows composed from Bg and transparency. Toolbar appearance uses a short upward reveal; reduced-motion preference removes the reveal and transitions. Depth distinguishes transient controls from records.

## Shapes

Controls have gently curved corners; tables and popovers use the Surface radius. Count badges, views, severity/status pills and tags are fully rounded. Dots repeat semantic text color. A selected row combines a subtle accent-tinted background with the explicitly requested 3px left strip, inset vertically inside the row.

## Components

### Views and query counts

All Findings counts every finding. Active / Open includes open, discovered, debugging, confirmed and reported statuses. Critical & High includes those severities. Needs Evaluation includes findings without an evaluation or whose latest evaluation decision is NEEDS_VALIDATION or NEEDS_IMPROVEMENT; staleness alone does not add a record to this view. Latest means creation time, then ID.

View badges count across all records independently of current filters. The result count reflects the selected view plus all query filters. View links reset the query to their named view; Clear returns to All Findings. Search matches title, target, description and CWE. Filters retain existing field, platform, program, agent, evaluation and sort semantics. Filtered CSV exports this query; selected CSV intersects selected IDs with this query.

### Filters and focus

Native `details`/`summary` popovers contain labelled inputs and selects. Select changes submit through the existing session flow and close their popover, returning focus to its summary when appropriate. Escape closes open popovers and restores the active popover's summary; outside click closes them. Controls expose a 2px Accent2 focus outline with 3px offset; search also changes its border on focus. Icons use SVG; explanatory labels remain accessible.

### Table and selection

Titles link to finding details; program names link to their programs; evaluation links open the evaluation section and identify stale or absent evaluation. Checkboxes have record-specific accessible names. Select all applies to visible rows and becomes indeterminate for a partial selection. Existing keyed fragment refreshes preserve checked state for retained rows, then recompute count and strip state; records leaving the view are no longer selected.

### Floating bulk actions

A polite live count announces selection. Status, agent and severity menus submit real bulk actions; Export downloads selected records; Delete requires browser confirmation. Clear selection hides the toolbar, closes its menus and returns focus to select all. If the toolbar disappears while focus is inside it, focus moves to select all or the result heading. The page's existing mobile add button is hidden while the toolbar is visible. Without JavaScript, bulk controls remain available through the ordinary form.

## Do's and Don'ts

### Do:
- **Do** preserve actual query counts and existing record/status/evaluation semantics.
- **Do** keep table overflow local and transient controls keyboard accessible.
- **Do** derive hover, selection and focus states from the existing theme variables.

### Don't:
- **Don't** change the global theme, sidebar or other surfaces through this scoped contract.
- **Don't** infer that global view badges are counts of the currently filtered result.
- **Don't** present synthetic demonstration records as operational findings.
