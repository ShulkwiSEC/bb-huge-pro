# Report images — operator playbook

Images are evidence, not decoration. A report that only describes a request/response
in prose is weaker than one that shows it. Apply this on top of the platform format
and PoC rules in `.opencode/rules/reporting.md`; load `.opencode/skills/asciinema-poc/SKILL.md`
for the capture-to-upload pipeline this depends on.

## 1. Every image goes through postimages.cc first — never a local path

Never embed a local path (`file://...`, `images/foo.png`, `./screenshots/x.gif`,
an absolute filesystem path) in a report body. A local path is dead on arrival —
the platform/triager has no access to this machine's filesystem. Every image, GIF,
or screenshot destined for a report body must be uploaded with the `postimages`
MCP's `postimages_upload` tool first, then embedded with the markdown it returns:

```
[![poc-28-stencil-cli-path-traversal.gif](https://i.postimg.cc/pTL9Xth1/poc-28-stencil-cli-path-traversal.gif)](https://postimg.cc/yJ26vtTF)
```

This applies on HackerOne, Bugcrowd, Intigriti, YesWeHack, and HackenProof.
**Not Bugbounty.sa** — its Quill editor has no embedded-image support at all;
keep using the PNG/JPEG/PDF `--attach` flow there instead (see `reporting.md`).

HackenProof's own editor also supports pasting an image directly into the body
from the clipboard/file manager, as an alternative to a hosted link. Default to
the `postimages_upload` markdown link there anyway — a `postimg.cc` link renders
fine in that editor too, and keeps the artifact hosted/durable instead of living
only inside the platform's own report body.

`postimages_upload` is one stable tool with one contract — it hosts on
postimages.cc by default and falls back to another vendor automatically if
that's down (see `mcp_servers/postimages-mcp/README.md`). Never branch on
which vendor actually served an upload; call the one tool and use whatever
`markdown` it returns. The upload *failing* (not the vendor used) is the
only outcome worth handling — see rule 3.

The artifact still gets written to the filesystem mirror
(`programs/<slug>/findings/poc_<finding-id>_<slug>.<ext>`) as usual — the local file
is the source the upload reads from and the durable copy on disk; it is never what
gets pasted into the report body.

## 2. Two or more related images in one step/category → a markdown table

A single image gets a single embed. Once a step or finding category needs **more
than one** image side by side (before/after, a multi-step attack chain, step 1
through N of a PoC), lay them out in a markdown table instead of stacking separate
embeds — it reads as a sequence, not a scattered image dump:

```markdown
| Step 1: Intercepting Password Reset | Step 2: Running Brute Force Attack |
| :---: | :---: |
| ![Step 1: Intercepted HTTP Reset Request with target email](https://i.postimg.cc/.../ato_01_request_intercept.png) | ![Step 2: Burp Suite Intruder running 0000-9999 OTP brute force](https://i.postimg.cc/.../ato_02_intruder_attack.png) |
| **Step 3: Capturing Valid 200 OK Response** | **Step 4: Accessing Victim Dashboard (Compromised)** |
| ![Step 3: Successful HTTP 200 response revealing session token](https://i.postimg.cc/.../ato_03_success_token.png) | ![Step 4: Browser view of the victim account profile page](https://i.postimg.cc/.../ato_04_account_takeover.png) |
```

Every cell's image URL is a `postimages_upload` `direct_url` (or the full
`[![alt](direct_url)](page_url)` markdown) — the table is a layout wrapper around
rule 1, not a substitute for it. Caption every cell (bold text row above, or the
alt text) so the table reads standalone without the surrounding prose. This table
layout is HackerOne/Bugcrowd/Intigriti/YesWeHack/HackenProof only — Bugbounty.sa's editor has
no table support either (per `reporting.md`), so a multi-step PoC there stays as
separate numbered PNG/JPEG attachments.

## 3. No report ships without images

A CONFIRM verdict with zero images in the report body is incomplete. At minimum,
every report needs one image proving the PoC executed (a terminal recording frame,
a request/response screenshot, or an in-browser capture of the resulting state).
If the evidence profile is pure HTTP request/response text with nothing visual to
show, that is still worth a screenshot of the request/response in Burp/DevTools —
raw text blocks are not a substitute for showing it. Treat a missing image the same
as a missing reproduction step: incomplete evidence, not a stylistic nice-to-have.

## 4. Default to showing, not telling

Humans read images faster and trust them more than prose. Use an image whenever one
would explain something faster than another sentence would — not only the single
"proof" screenshot. Concretely, look for an image opportunity at each of:

- **PoC / reproduction** — every state-changing step that has a visible result.
- **Impact overview** — the end state an attacker reaches (victim's dashboard,
  the leaked data, the escalated role) framed as the payoff, not just the request.
- **Before/after comparisons** — the authorized vs. unauthorized state, side by
  side (rule 2's table layout).
- **Tool output that is naturally visual** — Burp Intruder/Repeater panels, browser
  DevTools, a terminal recording frame — over a copy-pasted text transcript, when
  both are available.

When in doubt, add the image. A report with too many well-captioned images is never
the rejection reason; a report with too few, or with dead local-path links, is.
