# Pattern Intelligence

Pattern Intelligence turns trusted portal facts into explainable, reusable testing suggestions.
It recommends and composes work; it never executes actions, expands scope, or bypasses approval.

## When to use it

Run `bb_match_patterns` after loading a program and after meaningful new evidence changes its
assets, endpoints, technologies, identities, observations, or relationships. Do not rerun it after
every request when the target facts are unchanged.

## Workflow

1. Load `bb_get_program_brief` and the relevant portal records.
2. Call `bb_match_patterns({program_id, limit, explain: true})`. Portal facts are included
   automatically. Add `signals` only for normalized facts not yet represented by the portal.
3. Review each match's score, confidence, missing/negative signals, graph bindings, and sources.
   Use `bb_get_pattern_trace` before relying on an existing instance.
4. Use `bb_get_pattern({pattern_id, view: "planning"})` for fuller guidance. Request the
   `execution` view only when performing an already authorized action.
5. Use `bb_compose_patterns` when several matches apply. The result is a deterministic,
   dependency-ordered plan with conflicts and policy gates; it does not execute the plan.
6. Continue normal scope, evidence, validation, and approval checks. A Pattern match is a lead,
   never proof of a vulnerability.
7. If target evidence suggests a reusable correction or improvement, call
   `bb_propose_pattern_change` with portal-owned `source_refs`. The proposal enters review and does
   not edit trusted Pattern definitions.

## Signal trust

Signals may be strings or objects containing `id`, `assertion`, and `source_ref`.

- Bare strings are `inferred` and untrusted.
- `observed` and `confirmed` signals require a typed, program-owned `source_ref` such as
  `observation:17`, `endpoint:42`, `finding:9`, or `artifact:6`.
- `inferred` and `predicted` signals may omit a source, but cannot become trusted merely because an
  agent supplied them.
- Never invent a normalized signal or evidence reference. Unknown values are rejected.

## Tools

| Tool | Purpose |
|------|---------|
| `bb_list_patterns` | Discover active Patterns by maturity, facet, tag, or projection view. |
| `bb_get_pattern` | Read one stable Pattern in recognition, planning, or execution view. |
| `bb_match_patterns` | Match trusted program facts and persist explainable candidate instances. |
| `bb_compose_patterns` | Resolve dependencies, ordering, conflicts, capabilities, and approval gates without execution. |
| `bb_list_pattern_instances` | Review durable candidate, confirmed, rejected, or stale matches for a program. |
| `bb_get_pattern_trace` | Inspect the evidence, predicates, signals, and graph bindings behind an instance. |
| `bb_propose_pattern_change` | Submit an evidence-linked improvement for operator review. |

## Provider attribution

Set `created_by` on proposals to the provider actually making the mutation: `claude`, `codex`, or
`opencode`. Never borrow another provider identity. Canonical Pattern definitions are trusted
repository knowledge and are changed only through the reviewed compiler workflow.
