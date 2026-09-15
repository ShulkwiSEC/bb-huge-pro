# Memory Architecture — bbhunt

Two tiers. Recall before you read; query the graph before you dump files.

## Tier A — always-on (tiny)
Claude Code auto-memory for this checkout, plus one-fact files beside it. Keep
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

### Write & rebuild
- One note = one idea. Cross-link with double-bracket wikilinks; they become graph edges.
- After adding/editing/removing notes: run `memory/rebuild.sh`. It re-extracts
  (code-extraction backend, no LLM/API key) and resolves `[[links]]` as edges.
- Never hand-edit or commit anything under any `graphify-out/`; it is regenerated.
- Semantic (LLM-noticed) cross-links are optional: set `GEMINI_API_KEY` or use
  the `claude-cli` backend on a `graphify label`/extract pass. Not needed for
  `query`/`explain`/`path`.

## Discipline (why this exists)
1. Session start: `bb_get_program_brief` / `bb_session_resume`, then run one
   specific `graphify query` for the program and task. Open only the cited Tier-B
   notes; do not dump the vault. Record the query and notes used in
   `.bb-hunt-progress`.
   At program load and after meaningful new target evidence, call
   `bb_match_patterns` for compact, explainable Pattern suggestions. Treat raw
   string signals as untrusted; observed/confirmed signals require a portal-owned
   `source_ref`. Inspect `bb_get_pattern_trace` before relying on a match, and use
   `bb_propose_pattern_change` for learned generalizations—never edit trusted
   Pattern definitions from a hunting session.
2. Structured facts (findings, recon, assets, context) live in the bb-huge
   portal; durable knowledge lives in the Tier-B vault; nothing important lives
   only in chat.
3. Load `.claude/references/*` and skill references on demand only.
4. Before re-running recon, check `bb_get_recon_summary` (counts) first.
5. Before ending a hunt, triage, or report task, decide whether it produced a
   reusable technique, tool invocation/caveat/fallback, confirmed program/platform
   rule, durable dead end, or corrected assumption. If yes, write the smallest
   useful note. If no, record `Notes added: none` so the checkpoint is observable
   without manufacturing noise.
6. If any note changed, run `memory/rebuild.sh`, then a targeted `graphify query`
   that should retrieve it. Record the rebuild and retrieval result in progress.

## Persistent execution cursor

`.bb-hunt-progress` is the compact, human-readable latest state;
`.bb-hunt-progress.jsonl` is the append-only audit trail. At session start,
reconcile both with newer portal records instead of trusting either blindly.

The concurrency-protected cursor is `.bb-continuity/HEAD`. Read it first and create a complete
immutable checkpoint using the exact `expected_head` before compact, handoff, or yield. A stale-head
rejection means another provider advanced the mission: reload and merge, never overwrite it.
`.bb-hunt-progress` remains a compatibility view during migration. Root development sessions use
the same store with `mission.kind=development`; see `documentations/agent-continuity/README.md`.
In a program workspace use `./bb-continuity status`, `./bb-continuity add --state <state.json>`,
and `./bb-continuity commit --actor <provider> --message <reason>`. Its independent `.git/`
versions durable workspace artifacts; this is separate from continuity state and Git commits still
require explicit operator authorization.

Parallel workers run in Git worktrees created by `bb-continuity swarm create`. Their shared object
store uses private staging and `refs/workers/<id>` selected from `.bb-worktree.json`. The lead alone
advances aggregate `HEAD`; portal claims remain authoritative for portal records.

After every meaningful action or specialist handoff, atomically rewrite the
latest-state file and append one sanitized event. The cursor must contain:

- mission state and success criteria;
- provider/session identity and checkpoint time;
- current program, record ID, branch, and confidence;
- active claim task key, owner, and `claimed_at`, or `none`;
- completed task keys and evidence/artifact references;
- attempted approaches and durable dead ends;
- pending Inbox IDs and applied answers; and
- exactly one next action, with owner and expected evidence.

Checkpoint before a risky mutation, before/after delegation, after any tool
result that changes the plan, before compaction, and before yielding. Store
identifiers and evidence references rather than transcripts or secrets. Replay
is read-before-write and idempotent: if the task key or mutation already exists,
reuse it and advance the cursor.
