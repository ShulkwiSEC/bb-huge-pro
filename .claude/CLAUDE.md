# bbhunt — Working Rules

## Platforms & report style
Two platforms in use. Pick style by where the report goes:

- **Bugbounty.sa** — NO MARKDOWN. Fields render literal text, so `#`, `**`,
  backticks, code fences and `[](links)` show up broken. Write PLAIN TEXT.
  Load `.claude/references/report-style-bugbountysa.txt` before writing.
- **HackerOne** — Markdown IS supported; use it. Load
  `.claude/references/report-style-hackerone.md` before writing.

Both: PoC/exploit code is mandatory, one vuln per report, no raw scanner
output as the body, must show impact on the in-scope asset.

## Memory & token discipline
Source of truth = bb-huge portal + the graph-indexed `memory/` vault, NOT raw
files or chat. Recall before you read; query the graph before you dump files:
`graphify query "<q>" --graph memory/graphify-out/graph.json`. Rebuild after
editing notes: `memory/rebuild.sh`.
Full architecture (2 tiers, shared + per-program, how to write/query/rebuild):
see `.claude/rules/memory.md`.

## Scope guard
Only test assets in the active program's scope.yaml. No subdomain wildcard
unless explicitly granted.
