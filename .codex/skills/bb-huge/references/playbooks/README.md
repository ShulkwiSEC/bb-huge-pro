# bb-huge hunt playbooks

Playbooks are focused routes inside the shared bb-huge lifecycle. They do not create independent
prompt/persona workflows. Every playbook inherits scope, evidence states, continuity, and operator
gates from `SKILL.md`.

| Playbook | Use when |
|---|---|
| `new-target-triage.md` | fresh target needs a compact model + first hypotheses |
| `full-web-assessment.md` | ranked web surface has multiple independent hypotheses |
| `authz-sweep.md` | controlled identities support ownership/role/tenant tests |
| `api-assessment.md` | API/GraphQL/mobile-client operations are known |
| `google-api-key-assessment.md` | an `AIza...` Google API key or Firebase config is found |
| `confirm-and-report.md` | a hypothesis has a reproducible positive signal |

Default parallelism is at most three independent branches. One hypothesis has one active owner.
Automation discovers leads; evidence and causal reproduction decide promotion.
