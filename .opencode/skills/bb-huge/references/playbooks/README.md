# Hunt playbooks — multi-agent, tool-first

Reusable, ordered playbooks the **lead orchestrator** runs by dispatching the vuln-class
specialists in `.opencode/agents/`. Each playbook = stages, one owner per stage, parallel rules
(≤3 per `.opencode/rules/orchestration.md`), evidence aggregation, and stop conditions. Every stage
is **tool-first** — specialists RUN `../tool-arsenal.md`, then verify by hand.

These are lead-executed reference flows, not slash commands — portable across all 3 harnesses via
the skills sync. The lead claims/releases queue items and merges by proof, never consensus.

| Playbook | When | Owners (in order) |
|---|---|---|
| [new-target-triage](new-target-triage.md) | fresh target/program | recon-agent → js-recon-hunter → exposure-hunter |
| [full-web-assessment](full-web-assessment.md) | ranked surface ready | vuln-class hunters (fan-out ≤3) |
| [authz-sweep](authz-sweep.md) | authenticated surface | identity-manager → access-control + auth + oauth-sso |
| [api-assessment](api-assessment.md) | API/Swagger/GraphQL found | api-security + graphql + auth |
| [confirm-and-report](confirm-and-report.md) | a hunter confirmed a primitive | validator → chain-builder → report-writer |

Always: scope + policy first, save machine-readable output, one item = one owner, external
submission is operator-gated.
