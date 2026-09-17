# 05 — Memory architecture (and how to upgrade it)

Rule of the house (`.claude/CLAUDE.md`, `.claude/rules/memory.md`): **recall before you read;
query the graph before you dump files.** Structured facts live in the portal; durable knowledge
lives in the vault; nothing important lives only in chat.

## Current: two tiers

### Tier A — always-on (tiny)
`.claude/agent-memory/<agent>/` — one-fact markdown files + a `MEMORY.md` index loaded each
session. Frontmatter typed `user | feedback | project | reference`. Keep it to a handful of
one-liners pointing at Tier B or the portal.

### Tier B — on-demand, graph-indexed (the knowledge base)
`/data/Work/bb-huge/` is the Obsidian vault + Graphify corpus. Organized **by domain**:
```
memory/
  MEMORY.md            entrypoint / maps of content
  architecture/  hunting/  operations/  platforms/  tools/
  techniques/  patterns/  research/  decisions/  lessons/  snippets/
  programs/<slug>/     private per-program (git-ignored)
graphify-out/graph.json  derived index (never hand-edit)
```
Query it:
```
graphify query   "<question>"  --graph graphify-out/graph.json
graphify explain "<node>"      --graph graphify-out/graph.json
graphify path    "A" "B"       --graph graphify-out/graph.json
graphify god-nodes             --graph graphify-out/graph.json
```
Write & rebuild: one note = one idea, cross-link with `[[wikilinks]]` (they become graph edges);
after any add/edit/remove run `memory/rebuild.sh`, then a targeted `graphify query` to confirm
retrieval; record the rebuild + result in `.bb-hunt-progress`.

`memory/snippets/` is the shared human/agent script repository. Methods live once under
`catalog/<method-slug>/` and use technology/vulnerability metadata as dynamic facets. Query it with
`bb script retrieve <tech>`, `bb script query <vulnerability>`, or
`bb graph retrieve-method "<need>"`; the existing workspace `memory` symlink mounts it everywhere.

## Cognitive-purpose organization (implemented)
The current domain folders answer "what area is this about"; they don't answer "what is this
memory *for*". Interactive sessions need the second question answered to recall the right thing.
**This is a re-cut, not a second root** — do not create a parallel `memory/`; extend the taxonomy.

| Add / re-cut | Kind | Answers |
|---|---|---|
| `patterns/<class>/` | recognition | "What kind of bug is this, before I decide how to attack it?" |
| `techniques/<class>/` | procedural | "How do I perform this attack?" (already exists — keep) |
| `wiki/<topic>/` | semantic | "How does this thing actually work?" |
| `playbooks/` | class workflow | "Order of operations for JWT / SSRF / IDOR?" |
| `heuristics/` | decision rules | "Given these signals, what should I prioritize?" |
| `failures/` | ruled-out | "Have I already excluded this approach?" |
| `observations/` | raw facts | inputs, not conclusions |
| `reasoning/` | evidence→hypothesis chains | "How did evidence become a hypothesis last time?" |

Keep the existing `architecture/ operations/ research/ decisions/ lessons/ tools/ platforms/` — they
are still valid *domain* cuts. The graph already spans folders, so cross-purpose links (a
technique ↔ the pattern that recognizes it ↔ the wiki concept it leans on) land in one community.

## Mandatory-retention discipline (adopt verbatim from oh-my-ctf)
1. Before a task, consult existing memory.
2. The moment you find a reusable asset (command, workaround, false-positive pattern, dead end),
   write it to the right purpose folder — small details count, not just big wins.
3. Before creating a note, run **≥2 differently-worded** `graphify query` searches +
   `graphify explain` on the closest hit; **upgrade the canonical note** if the new method
   supersedes, else add a reciprocally-linked alternative. Never a second root, never a duplicate.
4. Rebuild the graph; re-query every changed concept to confirm it resolves to one canonical note.
5. Record queries + the upgrade-or-reference decision in continuity.
6. End-of-task checkpoint: decide if the task produced a reusable technique/tool-caveat/rule/dead-
   end/corrected-assumption. If yes, write the smallest useful note. If no, record `Notes added:
   none` so the checkpoint is observable without manufacturing noise.

## How this scales without manual growth
The portal grows structured memory as interactive sessions write Observations, Hypotheses, and
Findings (see [01](01-architecture.md)). The vault grows through the retention discipline above.
Fresh sessions reload the compact portal brief, progress file, and targeted memory notes rather
than depending on a provider transcript.

Execution state is not knowledge memory. Versioned `.bb-continuity/` checkpoints preserve the
mission cursor and portal/memory references; `memory/` preserves reusable knowledge. See
`documentations/agent-continuity/README.md`; do not copy checkpoint narratives into the vault.
