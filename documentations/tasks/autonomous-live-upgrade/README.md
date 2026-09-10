# Autonomous Live Upgrade — task folder

The build order + acceptance gates that turn the `documentations/system/` design into shipped, live
software. A coding agent (Claude Code / Codex) executes this folder.

## Read in this order
| File | Purpose |
|---|---|
| [Goal.md](Goal.md) | What we're shipping and why (entry point) |
| [long-term-goal.md](long-term-goal.md) | Durable outcome, required behavior, **completion gates**, non-goals |
| [short-term-goals.md](short-term-goals.md) | The ordered build plan (phases) + live continuation checklist |
| [reference.md](reference.md) | What exists vs. what to build; ownership boundaries; design decisions; pointers |
| [console-spec.md](console-spec.md) | The live console spec + **oh-my-ctf parity comparison (100% + extras)** |
| [workflow-matrix.md](workflow-matrix.md) | End-to-end acceptance scenarios (install → report → publish/save) |
| [definition-of-done.md](definition-of-done.md) | The final DoD checklist example |

## How to work this folder (the contract)
1. Read `Goal.md` → `long-term-goal.md` → `reference.md`. Then open the design docs it cites in
   `documentations/system/` — don't re-derive design, follow it.
2. Continue the **first incomplete, currently-safe** item in `short-term-goals.md`. One item at a
   time; prove each with output/test/evidence before checking it.
3. For every code change follow `documentations/system/08-development-lifecycle.md`
   (understand→design→smallest change→test→docs→memory→commit) and its validation gate. Dispatch the
   `dev-lifecycle-architect`, `deployment-architect`, and the UX team (`ux-lead`/`ux-web-architect`/
   `ux-cli-architect`) for their domains.
4. Update `short-term-goals.md` after each item: evidence, remaining work, exact next action. Keep a
   `## Current truth` section reconciled.
5. Never claim the goal done until **every** completion gate in `long-term-goal.md` and **every** box
   in `definition-of-done.md` is proven. Passing unit tests alone is insufficient; one successful
   run is insufficient (see the non-goals).
6. Respect the hard constraints in `Goal.md` at all times. A scope-guard or operator-gate violation
   is an automatic failure.

## Stop conditions
- Rate limit / provider outage: record the next eligible time; continue safe offline work
  (schema/tests/docs); do not lower the standard.
- Blocked on operator-only knowledge (credentials, a materially ambiguous product decision):
  `bb_ask_operator`, record the ID, continue independent work.
- Before stopping, leave the first unchecked short-term item accurate and actionable.

## Where the truth lives while building
- Design: `documentations/system/`. SDK facts: `documentations/sdk-references/`. Prior art:
  `/data/Work/oh-my-ctf` (+ `documentations/sdk-references/oh-my-ctf-prior-art.md`).
- Runtime/state: the portal DB + `programs/<slug>/.bb-hunt-progress(.jsonl)`.
- This folder's `short-term-goals.md` is the live build checkpoint.
