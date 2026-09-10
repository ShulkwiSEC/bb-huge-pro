# 05 — Memory architecture (and how to upgrade it)

Rule of the house (`.claude/CLAUDE.md`, `.claude/rules/memory.md`): **recall before you read;
query the graph before you dump files.** Structured facts live in the portal; durable knowledge
lives in the vault; nothing important lives only in chat.

## Current: two tiers

### Tier A — always-on (tiny)
`.claude/agent-memory/<agent>/` — one-fact markdown files + a `MEMORY.md` index loaded each
session. Frontmatter typed `user | feedback | project | reference`. Keep it to a handful of
one-liners pointing at Tier B or the portal. (The lead-orchestrator's is where the oh-my-ctf
prior-art pointer and the port/gate gotchas live.)

### Tier B — on-demand, graph-indexed (the knowledge base)
`/data/Work/bb-huge/` is the Obsidian vault + Graphify corpus. Organized **by domain**:
```
memory/
  MEMORY.md            entrypoint / maps of content
  architecture/  hunting/  operations/  platforms/  tools/
  techniques/  patterns/  research/  decisions/  lessons/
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

## The upgrade: organize Tier B by *cognitive purpose* **[design]**
Prior art: `oh-my-ctf`'s `memory/` (see [../sdk-references/oh-my-ctf-prior-art.md](../sdk-references/oh-my-ctf-prior-art.md)).
The current domain folders answer "what area is this about"; they don't answer "what is this
memory *for*". An autonomous loop needs the second question answered to recall the right thing.
**This is a re-cut, not a second root** — do not create a parallel `memory/`; extend the taxonomy.

| Add / re-cut | Kind | Answers |
|---|---|---|
| `patterns/<class>/` | recognition | "What kind of bug is this, before I decide how to attack it?" |
| `techniques/<class>/` | procedural | "How do I perform this attack?" (already exists — keep) |
| `wiki/<topic>/` | semantic | "How does this thing actually work?" |
| `playbooks/` | class workflow | "Order of operations for JWT / SSRF / IDOR?" |
| `heuristics/` | decision rules | "Given these signals, what should I prioritize?" (feeds the [priority gap](06-goals-and-prompts.md)) |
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
The portal grows structured memory automatically (agents write Observations/Hypotheses/Findings as
they work — see [01](01-architecture.md)). The vault grows via the retention discipline above,
enforced by a `Stop` hook ([07](07-sdk-harness.md)) rather than operator diligence. The SDK's
**auto-compaction + CLAUDE.md re-injection** (see [../sdk-references/claude-agent-sdk.md](../sdk-references/claude-agent-sdk.md) §3)
keeps long hunts from overflowing while durable rules survive. That triad — portal + disciplined
vault + compaction — is what "no manual memory scaling" means in practice.
