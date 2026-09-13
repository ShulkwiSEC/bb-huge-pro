---
type: decision
tags: [ui, reporting, export, typography, operator-preferences]
status: active
date: 2026-09-13
---

# Report export: shared renderer, sanitized, expressive typography

**Context.** The operator asked for an HTML report download modelled on oh-my-ctf's writeup
export, with bb-huge's own creative design and logo.

**Decisions.**
1. Download only; no separate reader page (TOC/progress/focus mode) until a real need appears.
2. The Writeup tab switched from client `marked` (GFM, `breaks: true`) to the server renderer,
   because Python-Markdown parses agent Markdown differently and the two views must match.
3. Rendered HTML is sanitized with `nh3`; oh-my-ctf's unsanitized output would execute PoC
   payloads in a triager's browser.
4. Reading documents use several typefaces, sizes and colours on one page — the operator finds
   that more creative and friendlier to read. Current set: Fraunces (display serif), Space
   Grotesk (sub-heads/labels), Inter (body), JetBrains Mono (code/metadata). This applies to
   exported/reading documents; the working app keeps the compact, restrained style.

**Reverse when.** A platform requires a different export format, or offline use makes CDN fonts
and math/diagram libraries unacceptable (then inline or vendor them).

Related: [[finding-report-export]], [[operator-ui-preferences]], [[decisions]].
