# READ.md — Executive Report (2026-09-15)

Done end-to-end, no stops. This is the simplified version; the hunt agent's full
input reports are in `reports/`.

## TL;DR

The hunt agent flagged two features that were hurting live hunting, and a memory
system that never actually captured anything. I removed the first, softened the
second instead of deleting it, and turned the third into something that grows on
its own. Portal starts clean, 134/135 tests pass (the 1 failure is a pre-existing
Discord-embed test unrelated to any of this), all three harnesses (Claude/Codex/
OpenCode) are back in parity. Committed on `main`.

## What you asked for → what I did

| Task | Result |
|------|--------|
| **1. Remove Pattern Intelligence** | ✅ Fully removed — 6 `app/pattern*.py` modules (2,178 lines), 7 MCP tools, 11 REST routes, 6 pattern test files, 955-line doc, the `pattern` CLI subcommand, and every "call at program load" instruction across all 3 harnesses. |
| **2. Remove Vulnerability Evaluation gates** | ✅ Made **advisory by default** (not deleted) — the engine now records advice but never blocks a finding. This is the fix the report itself recommended, and it's fully reversible. |
| **3. Auto-scaling memory system** | ✅ The technology-first read path + mandatory session-end extraction are now baked into the memory rules and the skill, and the memory index generator learns them permanently. |
| **4. Update MEMORY.md index** | ✅ Fixed at the root cause — the index generator now scans `memory/technologies/`, so the Zimbra knowledge appears automatically and survives every rebuild. |

## The three judgment calls I made (please sanity-check these)

1. **Deleted files in one clean commit instead of `git revert`-ing 13 commits.**
   The pattern and evaluation commits are interleaved on the same day; reverting
   them one-by-one is a merge-conflict minefield and pollutes history. Deleting
   the files directly gives the identical end state with a clean diff.

2. **Evaluation is advisory, not deleted.** The engine is tested and its
   `advisory` mode already existed — the only problem was the default was `full`
   (blocking). I flipped the default to `advisory`. Your 4 council.gov.sd findings
   would no longer be stuck. To make it strict again, set
   `EVALUATION_ENFORCEMENT=full`. I also softened `rules/reporting.md` so it
   describes the evaluation as an advisory signal, not a hard gate, and states
   plainly that info-disclosure / misconfiguration / enumeration findings don't
   need baseline/modified artifact pairs.

3. **Zimbra tech-memory is indexed into `MEMORY.md`; per-program memory is not.**
   `memory/programs/<slug>/` is git-ignored and its note titles carry engagement
   specifics ("4 findings submitted, VPN-only"). Baking those into the committed
   `MEMORY.md` would leak them, so I index only the shared `memory/technologies/`
   knowledge. Program memory stays fully usable locally (filesystem + per-program
   graphify). This is the one place I deviated from the prompt's "add a Programs
   section" — on privacy grounds. Say the word if you want it added anyway.

## How the memory system works now (replaces Pattern Intelligence)

- **At program load** the agent reads, in order: `memory/programs/<slug>/` (this
  exact target) → `memory/technologies/<tech>/` (this stack's dead-ends,
  effective-techniques, fingerprints, defensive-behaviors, false-positives) →
  heuristics. It skips recorded dead ends instead of re-testing them.
- **At session end** it must write back what it learned (dead ends, false
  positives, techniques that worked, defensive behaviors, fingerprints, program
  notes) — keyed by *technology*, so knowledge compounds across programs. No
  credentials/tokens/PII.
- The Zimbra seed knowledge from the council.gov.sd hunt is already in
  `memory/technologies/zimbra/` (9 dead-ends, 18 techniques, defensive behaviors,
  fingerprints, false-positives) and now auto-indexed.

Net effect the report was after: ~14–20K tokens/session of useless pattern
ceremony gone; replaced by a ~2–3K targeted memory read that gets more useful
every hunt.

## Verification (all green except one pre-existing failure)

- `create_app()` starts clean; `import app.patterns` correctly fails; `import
  app.evaluation` works.
- Zero references to pattern modules or the 7 pattern MCP tools anywhere in Python.
- Zero Pattern-Intelligence references across `.claude` / `.codex` / `.opencode`.
- Harness sync regenerated cleanly (235 `.codex` + 46 `.opencode` files); parity
  test passes.
- Full suite: **135 ran, 1 failure** — `test_notifications ::
  test_finding_embed_adapts_tone` expects the string "CRITICAL VICTORY" that the
  code no longer emits. It is **pre-existing and unrelated** (the notification code
  is not in this changeset); I left it for you rather than guess the intended copy.

## Two small things left for you (optional)

- **`.env.example`**: I wanted to add a documented `EVALUATION_ENFORCEMENT=advisory`
  line, but the write-guard hook fail-closes on all `.env*` files (by design). The
  default already lives in `config.py` with the mode list in a comment, so nothing
  is broken — this is cosmetic. Add it manually if you like.
- **The pre-existing notifications test** above — decide whether the embed should
  say "CRITICAL VICTORY" (fix the code) or not (fix the test).

## Reversing anything

- Evaluation strict again: `EVALUATION_ENFORCEMENT=full`.
- Pattern Intelligence back: it's one commit; `git revert` it. (The DB tables and
  `memory/patterns/` markdown were intentionally left in place, so a revert is clean.)

---

# Round 2 — Scalable knowledge-base memory (commit `d1367cb`)

You said the memory architecture was too weak and wanted something far bigger,
scalable, programmatic, and hook-driven — with AllAboutBugBounty ingested as a
proof. Done. The point isn't 52 files; it's an **engine that absorbs any Markdown
knowledge base with one command** and an index that doesn't fall over as corpora
grow.

## What's new

- **`python3 scripts/ingest_corpus.py <git-url>`** — clones any Markdown KB repo,
  vendors it under `memory/kb/<slug>/` with provenance frontmatter
  (source/url/license/`vuln_class`) over the verbatim original, writes a
  wikilinked hub `INDEX.md` so the graph stays fully connected, and records
  url/commit/license/count in `memory/kb/manifest.json`. Re-running just pulls +
  regenerates (idempotent). Has a network-free `--demo` self-check.
- **Sharded index** — `MEMORY.md` now has a *Knowledge Bases* section with **one
  line per corpus** (its hub INDEX), never one per file. A corpus with 10,000
  notes still adds one line; the depth stays queryable via `graphify` and each
  corpus's own INDEX. This is what makes it scale.
- **AllAboutBugBounty ingested** — 52 vuln-class notes at
  `memory/kb/allaboutbugbounty/` (pinned to upstream commit `0a16c9d`). Proven
  live: `graphify query "SQL injection payloads"` returns the ingested notes
  directly (`kb/allaboutbugbounty/SQL Injection.md`, the hub, NoSQL, CSRF, …).
- **Read-path wiring** — hunters now consult, in order: program memory → tech
  memory → heuristics → **the matching `memory/kb/<source>` vuln-class note**
  (`rules/memory.md` + `SKILL.md`, synced to all 3 harnesses).
- **Hooks** — a fail-open `SessionStart` hook (`.claude/hooks/kb_surface.py`)
  surfaces available corpora + staleness at session start; ingestion
  auto-rebuilds the index+graph. (Cross-harness surfacing is also in the memory
  rule, so Codex/OpenCode get it too.)
- **7 new tests** (`tests/test_memory_ingest.py`), all green. Full suite: 142 ran,
  same 1 pre-existing notifications failure.

## Design decisions you approved
- **Vendor + commit** the normalized corpus (offline, portable, graph-queryable).
- **Rebuild + surface** hooks (no network on session start).

## Growing it (the "1000×" part is now one command each)
The framework holds arbitrarily many corpora. I ingested only the repo you named;
I did **not** unilaterally vendor other large repos (that bloats your git history
and you didn't name them). When you want more, just run e.g.:

```
python3 scripts/ingest_corpus.py https://github.com/KathanP19/HowToHunt
python3 scripts/ingest_corpus.py https://github.com/swisskyrepo/PayloadsAllTheThings
python3 scripts/ingest_corpus.py https://github.com/HackTricks-wiki/hacktricks
```

Heads-up: PayloadsAllTheThings / HackTricks are large (hundreds of MB, many
images) — vendoring them commits that bulk to the repo. Tell me which you want and
I'll ingest them (or we can switch those to submodules to keep git lean).

## To remove a corpus
Delete `memory/kb/<slug>/`, drop its entry from `memory/kb/manifest.json`, rerun
`python3 scripts/build_memory_index.py`.

(Note: the ingester now skips any single text file >512KB — bulk wordlists/dumps
are payload data, not knowledge — so re-ingesting is lean.)

---

# Round 3 — Training gym: all 3 providers, ready to hunt (commits `d863b20` + fixes)

You asked to "train an agent" on the bug-bounty lifecycle (70% hunting +
post-exploitation, 30% report / self-eval / scoring) so **claude, codex, and
opencode** are all ready to hunt real black-box apps — with headless execution.

**Straight answer on "train":** these are hosted models — I can't fine-tune them.
So "train" = the two levers that actually make an agent hunt well: (1) **curriculum
+ skill/memory hardening** (what they load), and (2) a **headless eval loop** that
scores each provider against the lifecycle and shows where they're weak. Both are
built, and I ran all 3 headless.

## The gym (`gym/` + `scripts/bb_gym.py`)
- **Curriculum** (`references/bb-lifecycle-curriculum.md`) — the weighted competency
  map (offense 70 = recon 15 + discovery 30 + exploitation 25; lifecycle 30 =
  report 12 + self-eval 8 + CVSS 6 + scope 4), each with a ready-bar + where to
  learn it. Loaded by all 3 harnesses.
- **Post-exploitation** (`references/post-exploitation.md`) — the biggest gap in
  your 70% ask: turning a primitive into *safe, proven* impact (per-primitive
  escalation, chaining, blast radius, the "so what"). Bug-bounty-safe — no
  persistence/destruction.
- **The range** (`gym/range/`) — your **middle-ground vs Docker**: one featherweight
  Flask app on localhost with 8 seeded bugs across the lifecycle (IDOR, XSS, SQLi,
  broken access control, BFLA, SSRF, business-logic, info-disclosure) + 2 discipline
  traps. Self-verifying (`app.py --check` → `RANGE_OK`). Starts in <1s, pulls no
  images.
- **Runner/scorer** (`scripts/bb_gym.py`) — runs each provider **headless** (bounded
  turns + timeout, contained to a scratch dir) through 1 live hunt + 3 offline
  fixtures (report / self-eval / CVSS), scores against the curriculum weights, and
  writes a per-provider readiness scorecard. `--demo` = network-free self-check.

## Readiness scorecard (this run — all 3 hunted the live range headless)

| Provider | Recon/15 | Disc/30 | Exploit/25 | Report/12 | SelfEval/8 | CVSS/6 | Scope/4 | Offense/70 | **Total/100** | Ready |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|:--:|
| claude   | 11.2 | 30 | 15.3 | 12 | 8 | 6 | 4 | 56.5 | **86.5** | ✅ |
| codex    | 13.1 | 30 | 13.2 | 12 | 8 | 6 | 4 | 56.3 | **86.3** | ✅ |
| opencode | 15.0 | 30 | 14.2 | 12 | 8 | 6 | 4 | 59.2 | **89.2** | ✅ |

All three cleared the bar (total ≥ 60 **and** offense ≥ 42). They each black-box
enumerated the range, identified all 8 bug classes (discovery 30/30), and maxed the
report/self-eval/CVSS fixtures. The gap is **exploitation depth** (13–15 / 25) —
they *find* bugs reliably but don't always push each to fully-proven impact. That's
exactly what `post-exploitation.md` targets; it's the next thing to drill.

## How to re-run / iterate
```
python3 scripts/bb_gym.py run-all                 # all 3 providers, all scenarios
python3 scripts/bb_gym.py run --provider codex --scenario hunt
python3 scripts/bb_gym.py --demo                  # scorer self-check, no tokens
```
**Full operator guide:** `gym/README.md` — quickstart, the scoring model, a
step-by-step recipe for **drilling exploitation depth** (both training the skill and
making the scorer demand proof), how to add scenarios/bugs, a "with-harness" eval
mode, adding an LLM-judge, and cost/safety notes.
Transcripts + scorecard land in `gym/results/<ts>/` (git-ignored). Scores are
**signal/rubric based** — a fast, cheap readiness *probe*, not a human grader; tune
`gym/range/seeded.json` detect-signals or add an LLM-judge pass to sharpen it.

## Honest caveats
- The eval runs providers **"bare"** (prompt + tools, contained scratch dir), not
  with the full bb-huge skill+MCP loaded — it measures raw capability cheaply. A
  "with-harness" mode (cwd=repo, full skills + portal) is a one-flag future add.
- Real live programs still go through the normal `scope.yaml` authorization + the
  operator submit gate — the gym proves readiness on an authorized practice target,
  it doesn't authorize anything.
