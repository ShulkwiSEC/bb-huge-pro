---
name: creative-markdown
description: Rich Markdown syntax available in the report_path file, confirmed supported by bb-huge's own renderer (the Writeup tab and HTML export). Adapted from oh-my-ctf's writeup renderer reference — same underlying extension set, different publish mechanism and platform-safety scope.
---

# Creative Markdown — one adaptive Markdown guide

This is the one adaptive Markdown authoring guide for every bb-huge report.
Use one source file and choose syntax by the destination renderer; do not switch
to a platform-specific prose template.

`app/reports.py` was ported verbatim from oh-my-ctf's writeup renderer (same
Python-Markdown + pymdown-extensions config — see
`documentations/system/16-report-export.md` for the exact extension list).
Everything below genuinely renders, today, in the portal's Writeup tab and
the standalone HTML export (`GET /findings/<id>/report.html`) — this isn't
aspirational syntax, it's confirmed against the actual renderer config.

## Renderer compatibility

This syntax is confirmed safe for the `report_path` file as **bb-huge's own
surfaces** (Writeup tab, HTML export) render it — that's real and verified.
It is **not** confirmed safe for the literal text pasted into an external
platform's own submission form, and `reporting.md` requires `report_path` to
be platform copy-ready. Two different renderers, two different guarantees:

- **Bugbounty.sa** — never. Its Quill editor isn't Markdown at all (HTML via
  the `bbsa` CLI conversion); none of this applies, per `reporting.md`.
- **HackerOne, Bugcrowd, Intigriti, YesWeHack, HackenProof** — these platforms'
  own editors are a different renderer than bb-huge's, with no confirmed
  pymdown-extensions support. Stick to the subset that's standard GFM and
  renders correctly almost everywhere — tables, footnotes, plain fenced code
  (no `{linenums hl_lines}` options), basic task lists. Treat the
  pymdown-exclusive blocks (admonitions, tabs, details, Mermaid, math) as
  enrichment for bb-huge's own view of the file, not something to rely on
  surviving a literal paste into that platform's form — verify the specific
  platform's editor renders it before using it in text you intend to paste
  as-is, and default to plain prose there if unverified.

In short: write the `report_path` file to be genuinely copy-ready for its
platform first (using that platform's requirements reference); layer in the syntax below only where it adds real value
to bb-huge's own rendering (the operator's review, the HTML export handed to
someone who wasn't there) without weakening the copy-ready literal text.

## Media (images, GIFs, videos)

Already covered by `.opencode/rules/report-images.md` and
`.opencode/skills/asciinema-poc/SKILL.md`/`.opencode/skills/browser-poc/SKILL.md`
— always publish via the `postimages` MCP's `postimages_upload` first, never
a local/`file://` path, and paste the returned `markdown` field verbatim.
This is the one piece of the original oh-my-ctf reference that doesn't carry
over unchanged: that project published media with a standalone
`scripts/publish_media.sh` shell script; bb-huge's equivalent is the
`postimages_upload` tool call, not a script.

```markdown
![Anonymous session-mint token execution on the production API](https://i.postimg.cc/.../poc.gif)

/// caption
The minted token is accepted on an endpoint that returns 401 without it.
///
```

Video — no raw `<video>` tags. Convert to GIF with `agg` (terminal) or
`ffmpeg`/the browser-capture pipeline (screen recordings) before embedding,
or link the published MP4:

```markdown
[Watch the full exploit session](https://i.postimg.cc/.../poc.mp4)
```

## Highlighted code

Line numbers and highlighted lines render server-side and survive the
standalone export. (This option set is pymdown-exclusive — see Scope above
before relying on it surviving a literal platform paste.)

````markdown
```python {linenums="1" hl_lines="3 6"}
import requests

token = requests.get(f"{BASE}/v1/authenticate/{tx_id}").json()["token"]
r = requests.get(f"{BASE}/v1/catalog-devices/{tx_id}/MTNAPP",
                  headers={"Authorization": f"Bearer {token}"})
print(r.status_code, len(r.content))
```
````

For a short inline token with language-aware highlighting:

```markdown
The vulnerable call is `#!python requests.get(url, headers=auth_header)`.
```

## Findings and warnings

Supported block types: `note`, `warning`, `danger`, `success`. Titles should
state the evidence, not just say "Note".

```markdown
/// warning | Root cause
The session-mint endpoint is declared `security: []` in the public OpenAPI
spec and issues a real JWT for any caller-supplied transaction ID.
///

/// success | Confirmed primitive
The minted token is accepted on an endpoint that returns `401` without it,
proving the authentication bypass.
///
```

## Collapsible evidence

For a long raw transcript, decompiler/debugger output, or a full request/
response dump that supports the finding but would interrupt the main
narrative if inlined. Keep the decisive lines in the visible text too — a
collapsed section is supplementary, not where the proof lives.

````markdown
/// details | Full negative-control transcript
    type: terminal

```text
$ curl -si -H "Authorization: Bearer tampered" $TARGET/v1/catalog-devices/x
HTTP/1.1 401 Unauthorized
{"error":"Error verifying token : invalid signature"}
```
///
````

## Comparison tabs

Consecutive tabs form one group. Keep groups to four tabs or fewer — a
request/response pair or a before/after state is the usual case.

````markdown
/// tab | Request
```http
GET /v1/catalog-devices/TEST123/MTNAPP HTTP/1.1
Authorization: Bearer eyJ...
```
///

/// tab | Response
```json
{"products": [...], "total": 62216}
```
///
````

## Figures and captions

Caption the immediately preceding image, table, quote, or other block.

```markdown
![Live device catalog returned with the minted token](https://i.postimg.cc/.../catalog.png)

/// caption
62,216 bytes of production catalog data, no credentials used.
///
```

## Attack diagrams

Mermaid fences render to diagrams in both the Writeup tab and the HTML
export. Useful for a multi-step chain the operator needs to follow at a
glance — keep node labels short.

````markdown
```mermaid
sequenceDiagram
    participant A as Attacker
    participant S as Session-mint endpoint
    participant P as Protected API
    A->>S: GET /authenticate/{any-id}, no credentials
    S-->>A: 200, valid session JWT
    A->>P: GET /catalog, Authorization: Bearer <minted>
    P-->>A: 200, live production data
```
````

## Math

`$...$` inline, `$$...$$` display — only when a real calculation is part of
the evidence (a CVSS derivation, a timing-attack probability), not
decoration.

## Task lists and footnotes

Task lists work well as a compact verification checklist. Footnotes are for
citations (a CVE, an RFC, prior disclosed-report precedent).

```markdown
- [x] Reproduced against production
- [x] Negative control confirms the gate is real
- [x] Scope-checked against the program's in-scope asset list

CWE-306: Missing Authentication for Critical Function.[^cwe]

[^cwe]: MITRE, "CWE-306," https://cwe.mitre.org/data/definitions/306.html
```

Before handing off: confirm there are no placeholder values, malformed
fences, empty tabs, or a diagram unrelated to the actual finding — and
re-check the Scope section above for whatever ended up in text meant for a
literal platform paste.
