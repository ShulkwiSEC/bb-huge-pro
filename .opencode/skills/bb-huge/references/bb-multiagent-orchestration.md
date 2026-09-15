# bb-huge multi-agent orchestration

Use `.opencode/rules/orchestration.md` as the authority. This reference maps the
portal queue to the installed primary specialists.

## Roles

- **Lead orchestrator**: reads compact state, claims/releases work, dispatches one
  primary owner, reviews evidence, and maintains continuity.
- **Primary specialist**: owns one bounded stage and returns the handoff required by
  `.opencode/rules/handoffs.md`.
- **Helper**: answers one falsifiable question. It cannot claim work, mutate portal
  lifecycle state, submit externally, or delegate again.

| Queue kind | Ready record | Primary owner | Result |
|---|---|---|---|
| `auth-access` | target needs a login / a second test account, none active | `identity-manager` | active account(s) by label + captured reusable session, or exact blocker |
| `triage` | open observation | `recon-agent` | evidence-backed enrichment or closure recommendation |
| `validate` | open/testing hypothesis | `validator` | PASS, KILL, DOWNGRADE, or CHAIN REQUIRED |
| `validate` | confirmed primitive needing a chain | `chain-builder` | reproduced chain or dry-cluster verdict |
| `report` | retained finding requiring final triage/report | `report-writer` | draft snapshot, lifecycle verdict, copy-ready report |
| field-specific | Web3 scope/code | `web3-auditor` | reproducible audit evidence for validation |

## Dispatch loop

1. Read `bb_get_program_brief` and `bb_get_next_work_item(kind, program_id)`.
2. Claim the returned item immediately with a stable lead-session identity.
   Fetch and claim each additional independent item before fetching the next;
   `next` can return the same record until its claim commits.
3. Give the owner the complete item, compact program rules, exact scope, relevant
   evidence/artifact paths, and the required handoff format. Never paste broad
   credentials or unrelated secrets into a prompt.
4. Review the result against stored evidence and program policy.
5. Persist the permitted result. `report-writer` may directly snapshot and mutate
   findings; analysis-only specialists return evidence for the lead to promote or
   close at the observation/hypothesis stage.
6. Re-call `bb_claim_work_item` with the same owner after meaningful results and
   before 30 minutes elapse to renew a long task. On failure or timeout, record
   the blocker and release with that same `claimed_by`; owners cannot release
   one another's claims.

Batch only independent claimed items, with at most three active specialists. Keep a
single owner per item and merge results by evidence. A platform-format rule change is
a report queue: enumerate all affected findings, dispatch `report-writer`, and verify
every original finding ID receives a verdict.
