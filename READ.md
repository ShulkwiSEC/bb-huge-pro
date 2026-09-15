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
