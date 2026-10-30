---
name: browser-poc
description: Use whenever a report needs a browser/UI-driven exploit demonstration (DOM XSS, a multi-step UI flow, CSRF/clickjacking, an OAuth redirect) rather than a CLI/HTTP one.
metadata:
  provenance: self-improving-skills

---
# Browser PoC evidence pipeline

The browser-automation counterpart to `asciinema-poc`: for an exploit that
only reproduces through a real page load (DOM XSS, a multi-step UI flow,
clickjacking, a CSRF form auto-submit, OAuth redirect theft), terminal
recording proves nothing — the evidence has to come from an actual browser
executing the page. Use `opencode-in-chrome` or `cloakbrowser` (whichever this
harness/session has available) to drive the real exploit, capture evidence
during that real run, then follow the same upload/embed pipeline as
`asciinema-poc`.

## What to capture: the impact, not just the trigger

A screenshot of the payload firing proves the bug exists. It does not prove
what the user asked a report to prove: what the attacker actually gets. Pick
the decisive moment by asking "what does the attacker now have access to?"
and capture *that*, not just the step before it.

- **Account takeover / session theft:** don't stop at the stolen
  token/cookie in a request header. Load the victim's session in the
  browser and screen-record *from inside the authenticated app* — the
  attacker looking at the victim's dashboard, profile, or data. The token
  alone is a mechanism; the logged-in view is the impact.
- **Privilege escalation:** record the UI actually reflecting the new
  privilege (an admin panel now reachable, an action button now present),
  not just a `200 OK` on the request that granted it.
- **Data exposure:** record the actual sensitive data rendered in the app's
  own UI where that's how a real user would see it, not only a raw JSON
  response (show both when the raw response is also useful evidence).

Apply this same question to anything else the finding touches: whatever the
attacker's concrete outcome is, the capture should show that outcome
happening, not merely the input that caused it.

## Minimum tooling, maximum reproducibility

A triager has to redo this. Every step beyond what's needed to show the
impact is a step that can fail on their machine or make them doubt the PoC.
Use the fewest tools genuinely needed — the agent-drivable set
(`opencode-in-chrome`/`cloakbrowser` for the browser, `curl`/the PoC script for
raw requests, `asciinema`+`agg` for terminal capture) covers nearly
everything. Don't reach for a proxy tool like Burp: it isn't something an
agent session can drive, so a PoC built around it can't be reproduced by the
next agent either, and a triager redoing it by hand from a Burp-dependent
writeup is exactly the friction this section exists to avoid. The
remediation evidence (showing the fix would actually close the gap) has no
fixed format — pick whatever's clearest for that specific bug.

## Steps

1. **Reproduce for real, not a dry run.** Navigate to the vulnerable page,
   perform the exact attacker steps (the same ones in the report's
   Reproduction section), and let the exploit actually fire through to the
   impact described above — don't stage a fake "what it would look like"
   screenshot, and don't stop recording at the trigger if the impact hasn't
   been shown yet.
2. **Capture during the real run, not after.**
   - Single decisive moment (the impact state defined above, not just
     payload execution): one screenshot at that exact point.
   - Multi-step flow (2+ meaningfully different states, e.g. trigger → then
     the impact state): use the `gif_creator` tool to record the whole
     sequence as a GIF — capture extra frames before/after each action so
     playback reads clearly.
   - Longer or interactive flow a GIF can't convey well: a short MP4/WEBM
     screen capture instead.
3. **Name and mirror** the artifact per the reporting convention:
   `poc_<finding-id>_<slug>.<png|gif|mp4|webm>`, copied into
   `programs/<slug>/findings/` alongside the finding's other evidence.
4. **Upload (non-Bugbounty.sa platforms only).** Same as `asciinema-poc`:
   call the `postimages` MCP's `postimages_upload` with `file_path` set to
   that artifact and `alt_text` set to its filename.
5. **Embed.** Paste the returned `markdown` field directly into the report
   body at the point where the exploit fires. Don't hand-roll the link.
6. **Verify.** A failed upload returns `{"status": "ERROR", ...}` — fall back
   to the local artifact path in the finding's notes and flag the upload
   failure; never leave a dead image link in a submitted report.

## Platform split (same as asciinema-poc — do not skip)

- **HackerOne, Bugcrowd, Intigriti, YesWeHack** — use the full pipeline above.
- **Bugbounty.sa** — Quill has no embedded-image support. Capture a single
  decisive screenshot (PNG) instead of a GIF/video, skip the upload step, and
  `--attach` the PNG directly via the `bbsa` CLI per `.opencode/rules/reporting.md`.

## When to use this vs. asciinema-poc

Pick by how the exploit actually reproduces, not by preference — a report
can use both when it genuinely has both a CLI step and a browser step:

- Reproduces via `curl`/a script/an API call with no browser involved →
  `asciinema-poc` (terminal recording).
- Reproduces only inside a real page (DOM execution, a UI flow, a redirect
  chain a browser must follow) → this skill.
