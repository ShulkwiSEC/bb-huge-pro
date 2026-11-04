# Memory Architecture — bbhunt

Two tiers. Recall before you read; query the graph before you dump files.

## Tier A — always-on (tiny)
opencode Code auto-memory for this checkout, plus one-fact files beside it. Keep
it to a handful of one-liners that point at Tier B or the portal.

## Tier B — on-demand, graph-indexed (the knowledge base)
`/data/Work/bb-huge/` is the Obsidian vault and Graphify corpus. It covers code,
documentation, skills, agent instructions, shared hunting knowledge, and safe
program-memory indexes. Graphify writes the derived graph to
`graphify-out/graph.json`; query it instead of reading whole directories.

### Layout (shared + per-program in ONE tree)
```
memory/
  MEMORY.md              vault entrypoint and maps of content
  architecture/          portal, harness, MCP, and workspace relationships
  hunting/               general lifecycle, evidence, validation, reporting
  operations/            source-of-truth and memory discipline
  platforms/             shared platform behavior
  tools/                 reusable installed-tool playbooks and caveats
  snippets/              executable methods + hunt guides + escalation playbooks
  technologies/<tech>/   shared per-stack dead-ends, techniques, fingerprints, defensive behaviors, false-positives
  kb/<source>/           ingested external knowledge bases (vuln-class corpora); see kb/manifest.json
  techniques/ patterns/  reusable methods and recognition notes
  research/               sourced durable conclusions
  decisions/ lessons/    rationale and validated feedback
  programs/<slug>/       private per-program knowledge (Git-ignored)
graphify-out/graph.json   derived repo-wide index, never hand-edit
.obsidian/                shared vault settings; local workspace state ignored
```
The root graph covers all safe, non-ignored repository content. Each program
workspace symlinks `memory/` and `graphify-out/` back to these root directories,
so the commands below work unchanged from either the repo root or a program.
Private program workspaces remain excluded; index one locally on demand with
`graphify update programs/<workspace_slug>`.

### Query it
```
graphify query "<question>" --graph graphify-out/graph.json
graphify explain "<node>"   --graph graphify-out/graph.json
graphify path "A" "B"       --graph graphify-out/graph.json
graphify god-nodes          --graph graphify-out/graph.json
```
Treat results as *leads to confirm against the actual note*, not a ranked answer.
Prefer specific note-title phrasing over vague questions.

For reusable offensive methods, query the shared `memory/snippets/` catalog through
`bb script retrieve <tech>`, `bb script query <vulnerability>`, or
`bb graph retrieve-method "<need>"`. Open only the cited method README, verify its
required context and side effects, then follow its guide/playbook links before
executing a helper. Graph retrieval discovers context; it never grants scope or
execution authorization.

Load `.opencode/skills/script-library/SKILL.md` for this workflow. After a method is
actually tried, record one concise signal with `bb script rate <method> --like` or
`--dislike --reason "<safe context>"`; inspect accumulated signals with
`bb script score <method>`. Do not rate an untried result or include secrets, PII,
tokens, or raw target data. Ratings reuse Graphify's local outcome memory and add
no portal/API or model call.

### Write & rebuild
- One note = one idea. Cross-link with double-bracket wikilinks; they become graph edges.
- After adding/editing/removing notes: run `memory/rebuild.sh`. It re-extracts
  (code-extraction backend, no LLM/API key) and resolves `[[links]]` as edges.
- Never hand-edit or commit anything under any `graphify-out/`; it is regenerated.
- Semantic (LLM-noticed) cross-links are optional: set `GEMINI_API_KEY` or use
  the `opencode-cli` backend on a `graphify label`/extract pass. Not needed for
  `query`/`explain`/`path`.

## Discipline (why this exists)
1. Session start: `bb_get_program_brief` / read `PROGRESS.md`. The dispatch brief
   already carries the vault notes the lane needs (`## RECALLED KNOWLEDGE`, filled
   by `scripts/knowledge_recall.py`), so a lane does not spend a turn searching for
   them: open a cited note before repeating a technique, and if that section reports
   no recall, proceed and say so in the handoff. Keep only decision-critical note
   references in `PROGRESS.md`.
   At program load and after meaningful new target evidence, the lead reads memory
   technology-first: (1) `memory/programs/<slug>/` for what was already tried on
   this exact target, (2) `memory/technologies/<tech>/` for what works and what to
   skip on this stack (`dead-ends.md`, `effective-techniques.md`, `fingerprints.md`,
   `defensive-behaviors.md`, `false-positives.md`), then (3) accumulated heuristics,
   then (4) the matching vuln-class note in an ingested corpus under `memory/kb/`
   (`memory/kb/manifest.json` lists what is available). Skip recorded dead ends
   instead of retesting them. Ingest a new reference corpus with
   `python3 scripts/ingest_corpus.py <git-url>` (vendors + indexes it under `memory/kb/`).
2. Structured facts (findings, recon, assets, context) live in the bb-huge
   portal; durable knowledge lives in the Tier-B vault; nothing important lives
   only in chat.
3. Load `.opencode/references/*` and skill references on demand only.
4. Before re-running recon, check `bb_get_recon_summary` (counts) first.
5. Session end (mandatory extraction): before ending a hunt, triage, or report
   task, capture what the session learned so the next one starts ahead. Write the
   smallest useful note for each that applies — to `memory/technologies/<tech>/`
   (shared, committed) or `memory/programs/<slug>/` (private, git-ignored):
   - dead ends (what failed and why, so it is not retried),
   - false positives (what looked like a bug but was not, and the tell),
   - techniques that worked (how, with the discriminating evidence),
   - defensive behaviors (how the target responded to probing),
   - technology fingerprints (version formats, default paths, port maps),
   - program notes (what is unique about this target).
   Key by technology, not just program name, so knowledge accumulates across
   programs. Never write credentials, tokens, raw responses, or PII. If nothing
   reusable was learned, add no note.
6. If any note changed, run `memory/rebuild.sh`, then a targeted `graphify query`
   that should retrieve it. Keep the useful note reference in `PROGRESS.md`.

## Current Work State

`PROGRESS.md` is the compact execution state and the only editable continuity
record. Update it when the goal, decisions, blockers, completed work, or next
action materially changes, and before compaction, handoff, or yield. Keep the file
human-readable and limited to the context contract; Portal records already own
observations, claims, findings, and evidence. Do not preserve detailed attempt or
conversation histories.

Portal records stay the source of truth for findings, claims, and evidence. Flask
refreshes the workspace mirror after successful API mutations, so providers do not
run a second post-tool sync.
Workers perform focused tasks and return concise evidence references to the lead.
The lead verifies results and updates Portal, Memory when reusable, and
`PROGRESS.md`.
