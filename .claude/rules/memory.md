# Memory Architecture — bbhunt

Two tiers. Recall before you read; query the graph before you dump files.

## Tier A — always-on (tiny)
Claude Code auto-memory: `~/.claude/projects/-data-Work-bbhunt/memory/MEMORY.md`
plus one-fact files beside it. Loaded into every session. Keep it a handful of
one-liners that *point* at Tier B / the portal — never paste detail here.

## Tier B — on-demand, graph-indexed (the knowledge base)
`/data/Work/bb-huge/memory/` is a markdown vault, also openable as an Obsidian
vault. It is graph-indexed by [graphify](https://github.com/Graphify-Labs/graphify)
into `memory/graphify-out/graph.json`. Query the graph instead of reading raw
notes — that is the token win.

### Layout (shared + per-program in ONE tree)
```
memory/
  MEMORY.md              index of the vault
  platforms/             SHARED — bugbountysa.md (plain text) · hackerone.md (md)
  techniques/            SHARED — reusable exploitation methods
  patterns/              SHARED — recon-signal -> vuln-class recognition notes
  programs/<name>/       PER-PROGRAM — scope, recon, findings context (e.g. nournet/)
  graphify-out/graph.json  DERIVED index — never hand-edit
  rebuild.sh             one-command rebuild (no API key)
```
One `graph.json` covers **shared + all programs at once**. For a single program,
filter by its `programs/<name>/` folder. A standalone per-program graph is one
command on demand: `graphify update memory/programs/<name>`.

### Query it
```
graphify query "<question>" --graph memory/graphify-out/graph.json   # BFS leads
graphify explain "<node>"   --graph memory/graphify-out/graph.json   # node + neighbors
graphify path "A" "B"       --graph memory/graphify-out/graph.json   # shortest link
graphify god-nodes          --graph memory/graphify-out/graph.json   # hubs
```
Treat results as *leads to confirm against the actual note*, not a ranked answer.
Prefer specific note-title phrasing over vague questions.

### Write & rebuild
- One note = one idea. Cross-link with `[[wikilinks]]` — they become graph edges.
- After adding/editing/removing notes: run `memory/rebuild.sh`. It re-extracts
  (code-extraction backend, no LLM/API key) and resolves `[[links]]` as edges.
- Never hand-edit anything under `graphify-out/`; it is regenerated.
- Semantic (LLM-noticed) cross-links are optional: set `GEMINI_API_KEY` or use
  the `claude-cli` backend on a `graphify label`/extract pass. Not needed for
  `query`/`explain`/`path`.

## Discipline (why this exists)
1. Session start: `bb_get_program_brief` / `bb_session_resume` + read Tier-A
   MEMORY.md. That IS the state — don't re-dump scope/policy files.
2. Structured facts (findings, recon, assets, context) live in the bb-huge
   portal; durable knowledge lives in the Tier-B vault; nothing important lives
   only in chat.
3. Load `.claude/references/*` and skill references on demand only.
4. Before re-running recon, check `bb_get_recon_summary` (counts) first.
