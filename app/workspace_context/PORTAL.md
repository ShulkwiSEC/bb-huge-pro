# Portal / MCP module
Load only when portal state, evidence logging, identities, specialist routing, or operator gates are needed.

## bb-huge portal
Use the portal `program_id` declared in the workspace `CONTEXT.md`.

Persist newly discovered attack surface as it becomes decision-relevant using the supported bb-huge MCP tools (`bb_add_asset`/batch, `bb_add_endpoint`/batch, `bb_add_recon`/batch). Prefer batching. Do not log every HTTP response as a standalone observation.

Use your actual provider as the `agent` argument for portal mutations.

### Logging discipline
- Observation: factual, compact, evidence-referenced.
- Hypothesis: falsifiable security claim with target, control/variant, expected differentiator, and next test.
- Finding: only after candidate-finding gates in `CONTEXT.md` are met.
- Never store secrets, raw credentials, PII, or full raw dumps in portal prose when an evidence reference is sufficient.
- Keep the human and agent work connected with `bb_graph_query` and `bb_graph_record_learning`. Record
  consequential skill/knowledge recalls, relation reviews, and next-action/hypothesis outcomes with an
  actor, subject, rationale, and evidence reference. Do not log a recall as useful until it was actually used.
- A `next_action` event requires concrete action text and outcome `recommended`; record `action_outcome` against the resulting
  next-action graph node so the recommendation and result remain linked.
- Check `bb_graph_review_queue` before treating inferred links as facts. For each decisive review, cite a
  program graph node, portal record, or recon source location; use `inconclusive` when the evidence does not decide it.
- Use `bb_graph_unlinked_nodes` to find nodes with no evidence relationship. This is a gap queue; inspect
  the source before adding any relationship, and leave unrelated records unlinked.
- Use `bb_graph_contradictions` to inspect opposing review decisions or different proposed corrections.
  The queue preserves disagreement and evidence; it does not decide which reviewer is right.

## Identity/session handling
If a target login/session is needed, read the workspace `secrets.md` mirror only when required. Save/update identities through the supported session/identity MCP tools. Never invent accounts, tokens, or roles.

## Evaluation and reporting pipeline
- Lead owns claims, routing, Current Work State, review, and operator gates.
- Route technical validation to `vulnerability-evaluator`; it returns the standardized
  `CONFIRMED` / `CONDITIONAL` / `INVALID` / `INCONCLUSIVE` evidence packet.
- Dispatch `report-writer` next for independent review, canonical/platform drafting,
  and evidence-based acceptance, severity, and bounty-range predictions.
- Return the exact draft to `vulnerability-evaluator` to invoke `bb_evaluate_vulnerability`.
- The portal `vuln-eval-2` result owns decision, severity, reason codes, and lifecycle state.
- Writer calls a report submission-ready only for a current, non-stale `TRIAGED`
  evaluation of its exact newest draft.
- Stale or missing proof returns to the lead/Triage Specialist.
- Triage and writing are sequential for one finding.
- External submission and follow-up remain operator-only.

## Operator questions
Use `bb_ask_operator` only for a real gate or missing prerequisite that cannot be resolved from workspace, portal, program rules, or authorized identities. Ask one concrete question and include the exact blocked next action.

## Harness feedback
If the harness causes a reproducible issue, recurring friction, or a concrete improvement opportunity, follow the active provider's `rules/harness-feedback.md`. Save/update one deduplicated report with the concrete goal/repro and notify the operator when it is ready to ship.

## Inbox
At session start/resume, check answered program Inbox items when the harness exposes them. Treat answered operator messages as current constraints/inputs and fold them into the active hypothesis or next action.

## Hunt graph facts
`bb_graph_record_learning` with `outcome=corrected` writes a durable human edge, so only a HUMAN may record it (the
portal form; agents and tools are refused and should record `incorrect`/`inconclusive` with evidence; their `correct`/
`incorrect` verdicts are stored as `agent_reviewed` and never raise confidence): `corrected_relation` must be a
registered predicate (see `bb_graph_query mode=ontology`), both nodes must exist, and `corrected_props` carries the
edge properties (flat scalars, no secrets or values). Attach `bb_attach_http_pair` exchanges for hosts that are
already portal assets; the graph reads their field names (never values) to build typed data-flow edges.
Review inferred hops with `relation_review` against `relationship:<id>`; reviews survive graph rebuilds.
