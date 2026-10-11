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
