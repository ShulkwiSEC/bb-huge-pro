# Rules Priority and Ordering

Rules load in priority order. When rules conflict, the higher-priority rule wins.
When rules are compatible, they compose (all apply).

## Priority Stack (highest → lowest)

| Priority | Source | Scope | Example |
|----------|--------|-------|---------|
| 1 | Operator instructions | Session | `bb_ask_operator` replies |
| 2 | Program-specific rules | Per-program | `programs/<slug>/CLAUDE.local.md` |
| 3 | Scope/policy files | Per-program | `scope.yaml`, `Policy.txt` |
| 4 | Core rules | Global | `orchestration.md`, `reporting.md`, `handoffs.md` |
| 5 | Domain rules | Global | `scriptkid.md`, `memory.md` |
| 6 | Reference docs | On-demand | `references/*.md`, skill bodies |

## Conflict Resolution

When two rules contradict:
1. **Higher priority wins.** Program policy overrides global rules.
2. **Specific beats general.** "Never test production" beats "test all endpoints."
3. **Safety beats speed.** Scope guard always wins over efficiency.
4. **Operator always wins.** Any operator instruction overrides everything.

## Truncation Rules

When context is tight, load rules in this order (last loaded = first evicted):
1. Always load: `orchestration.md`, `reporting.md`, `handoffs.md`
2. Load on dispatch: the specialist's agent body + its referenced skills
3. Load on demand: reference docs, methodology files, tool arsenals
4. Never skip: scope files, policy files, operator instructions

## Conflict Detection

If two rules in the same priority level contradict:
- Log the conflict with both rule names and the contradictory instruction
- Apply the rule that appeared more recently (last-write wins within tier)
- If still ambiguous, escalate to operator via `bb_ask_operator`

## Rule File Naming Convention

```
.opencode/rules/
├── orchestration.md    ← P4 (core): routing, delegation, thinking protocol
├── reporting.md        ← P4 (core): report format, PoC scripts, evidence
├── handoffs.md         ← P4 (core): handoff contract, reasoning trail
├── hooks.md            ← P4 (core): lifecycle hooks, scope/evidence guards
├── harness-integrity.md← P4 (core): use your own harness namespace, never another provider's
├── memory.md           ← P5 (domain): memory discipline, graphify
├── scriptkid.md        ← P5 (domain): tool-first hunting
├── comment-checker.md  ← P5 (domain): AI-slop detection
├── team-mode.md        ← P5 (domain): parallel coordination
├── boulder.md          ← P5 (domain): goal tracking
└── rules-priority.md   ← P4 (meta): this file
```

Program-specific rules go in `programs/<slug>/CLAUDE.local.md` and override
everything except operator instructions.
