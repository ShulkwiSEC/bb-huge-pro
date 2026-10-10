---
name: asciinema-poc
description: Record a terminal PoC with asciinema, convert it to GIF/PNG with agg, upload it to postimages.cc via the postimages MCP, and embed the returned markdown link in a report. Use whenever a report needs a CLI exploit demonstration, per the Asciinema media workflow in .opencode/rules/reporting.md.
---

# Asciinema PoC pipeline

End-to-end pipeline for turning a terminal PoC into a report-ready embed:
`asciinema rec` → `agg` convert → `postimages_upload` → paste `markdown` into
the report body. Extends the "Asciinema media workflow" section of
`.opencode/rules/reporting.md` — read that first for platform file-count/size
limits and the filesystem-mirror naming convention. For a multi-step PoC with
2+ frames worth showing, lay the recorded frames out in a markdown table per
`.opencode/rules/report-images.md` rule 2 instead of stacking separate embeds
(`poc_<finding-id>_<slug>.<ext>` under `programs/<slug>/findings/`).

## Prerequisites (one-time per machine)

```bash
# asciinema — terminal recorder
sudo apt-get install -y asciinema     # or: pip install asciinema / brew install asciinema

# agg — cast-to-GIF converter. The crates.io "agg" package is an unrelated
# library with no binaries; install from the real asciinema/agg repo:
cargo install --locked --git https://github.com/asciinema/agg
```

Verify with `asciinema --version` and `agg --version`. Both commands are
idempotent — re-running them on a machine that already has them confirms
the version rather than erroring.

## Platform split (do not skip this)

- **HackerOne, Bugcrowd, Intigriti, YesWeHack** — Markdown images work. Use
  the full pipeline below and paste the returned `markdown` field into the
  report body.
- **Bugbounty.sa** — the Quill rich-text editor does **not** support
  embedded images at all (see `.opencode/rules/reporting.md` and
  `.opencode/agents/report-writer.md`). Do not use postimages.cc hosting for
  inline embeds on this platform. Keep using the existing PNG/JPEG/PDF
  `--attach` flow with the `bbsa` CLI instead; stop after the `agg`
  `--last-frame-only` step below.

## Steps

1. **Record.** `asciinema rec /tmp/poc.cast`, run the PoC, `Ctrl+D` to stop.
2. **Convert.**
   - GIF (H1/Bugcrowd/Intigriti/YWH): `agg /tmp/poc.cast /tmp/poc.gif --cols 120 --rows 40`
   - Static PNG (Bugbounty.sa only): `agg /tmp/poc.cast /tmp/poc.png --cols 120 --rows 40 --last-frame-only`
3. **Name and mirror** the artifact per the reporting convention:
   `poc_<finding-id>_<slug>.gif` (or `.png`), copied into
   `programs/<slug>/findings/` alongside the finding's other evidence.
4. **Upload (non-Bugbounty.sa platforms only).** Call the `postimages` MCP's
   `postimages_upload` tool with `file_path` set to that artifact and
   `alt_text` set to its filename. First-time setup (account + one gallery +
   `POSTIMAGES_EMAIL`/`POSTIMAGES_PASSWORD`/`POSTIMAGES_GALLERY`) is in
   `mcp_servers/postimages-mcp/README.md` — if `postimages_list_galleries`
   reports zero galleries, that is an operator-only one-time step, not
   something to retry programmatically.
5. **Embed.** Take the returned `markdown` field
   (`[![alt](direct_url)](page_url)`) and paste it directly into the report
   body at the point where the PoC execution is shown. Do not hand-roll the
   link from `direct_url`/`page_url` separately — the tool already orders
   them correctly for a clickable, inline-rendering image.
6. **Verify.** A failed upload returns `{"status": "ERROR", "error": ...}`
   instead of a broken link — if that happens, fall back to referencing the
   local artifact path in the report body and note the upload failure in the
   finding's notes; never leave a dead image link in a submitted report.

## Example

```bash
asciinema rec /tmp/poc.cast
TARGET=https://target.com ATTACKER_TOKEN=xxx python3 poc_28_stencil-cli-path-traversal.py
# Ctrl+D
agg /tmp/poc.cast /tmp/poc.gif --cols 120 --rows 40
cp /tmp/poc.gif programs/<slug>/findings/poc_28_stencil-cli-path-traversal.gif
```

Then call `postimages_upload(file_path="programs/<slug>/findings/poc_28_stencil-cli-path-traversal.gif")`,
and embed the result:

```
[![poc-28-stencil-cli-path-traversal.gif](https://i.postimg.cc/pTL9Xth1/poc-28-stencil-cli-path-traversal.gif)](https://postimg.cc/yJ26vtTF)
```
