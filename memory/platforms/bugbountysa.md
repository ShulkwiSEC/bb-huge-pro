# Bugbounty.sa — Plain-Text Reports (no markdown)

Bugbounty.sa report fields do **not** render Markdown. `#`, `**`, backticks,
```fences```, tables and `[text](url)` show up as literal characters and look
broken. Write **plain text**: UPPERCASE section headers, dashed-line
separators, 4-space-indented payloads, raw URLs on their own line.

Full copy-paste template: `.claude/references/report-style-bugbountysa.txt`.

Contrast with [[hackerone]] which does support markdown. Every report here must
follow the active program's policy: PoC requirements, one-vulnerability rules, and no
scanner-output body, must show impact on the in-scope asset.
