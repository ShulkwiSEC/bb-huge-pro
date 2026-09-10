# 03 — Workflows: biggest to smallest

A workflow is a bounded, repeatable sequence inside a lifecycle. This file zooms from the largest
orchestration loop down to a single record mutation. Source of rules:
`.claude/rules/{orchestration,handoffs}.md`.

## Level 0 — The lead queue loop (biggest)
The lead orchestrator drives everything by claiming queue items and dispatching one owner each.

```text
loop:
  1. item  = bb_get_next_work_item(kind, program_id)
  2. claim = bb_claim_work_item(kind, item.id, claimed_by=<stable session identity>)
  3. dispatch the matching specialist with:
        - the full item + compact program brief
        - exact scope constraints (scope.yaml)
        - relevant artifact paths + cited memory notes
        - the handoff contract
  4. review returned evidence + the permitted portal mutation
  5. on success: the mutation moves the item out of its ready state
     on failure : add a precise blocker note → bb_release_work_item
```
Rules that bound it: default to **one** foreground specialist; **≤3** parallel workers only for
independent items or falsifiable branches; workflows (the `Workflow` tool) only for a finite,
repeatable batch with explicit inputs/aggregation/stop-conditions. One item → one primary owner.
Helpers may not spawn children, claim work, mutate lifecycle, contact platforms, or submit.

## Level 1 — Start & route (session start)
1. Read `bb_get_config`, program brief, scope/policy, continuity files.
2. Apply answered Inbox replies tied to *pending* IDs in `.bb-hunt-progress`
   (`bb_list_inbox(status="answered")`).
3. Run **one** targeted `graphify query` for the program+task; open only cited notes; record the
   query + notes in `.bb-hunt-progress`.
4. Read the relevant queue summary; do only enough inspection to classify the work.
5. Ensure authenticated work has a live identity/session first (dispatch `identity-manager` if not).

## Level 2 — Specialist dispatch + handoff
The lead passes a task-scoped prompt (never credentials, unrestricted session material, unrelated
PII, or raw vault secrets). The specialist returns a compact handoff (`.claude/rules/handoffs.md`):

1. **Item** — program, record type + ID, scope, objective.
2. **Verdict** — confirmed / rejected / exact blocker.
3. **Evidence** — reproducible commands, relevant responses, artifact paths, the policy/scope clause used.
4. **Mutation** — portal fields/status changed, or `none`; draft + note IDs.
5. **Verification** — how the lead independently re-checks.
6. **Next action** — one owner, one concrete step.

The lead **rejects** a handoff missing scope confirmation, reproducible evidence, a verdict, or
mutation accounting. Merge by proof, not consensus; send deficient work back to the same owner.

## Level 3 — A specialist SOP (example: recon)
Fingerprint → choose the narrowest specialist tool at lowest useful intensity → save
machine-readable output → manually verify candidates → log evidence/observations to the portal →
record the exact command/version/objective/artifact in continuity. `.claude/rules/scriptkid.md`:
scanner output is a lead, never a finding. (Recon-agent caps nuclei to one pass — no
rate-escalating reruns.) Each specialist has its own SOP; recon shown as the pattern.

## Level 4 — The report workflow (special: has its own queue)
Every report-format or program-rule change creates a **report review queue** for retained findings
on that platform (`.claude/rules/reporting.md`). Dispatch `report-writer` across the full affected
set; require a `bb_create_draft` snapshot before mutating a confirmed report; verify every original
finding ID receives a verdict. Confirmed → snapshot + rewrite + `status=confirmed`. Valid-but-
incomplete → stay `debugging`. Invalid → `denied`/`n/a`. Duplicate → `duplicate`. Never delete or
re-status `reported`/`rewarded`. **External submission always needs the operator.**

## Level 5 — A single MCP tool call (smallest network unit)
`bb_<verb>_<noun>(args)` → `mcp_server.py` wrapper → `api_get/post/patch/put/delete` →
`/api/v1/...` with `X-Dev-Key` → JSON back. Inbox tools are non-blocking (`bb_ask_operator`
persists + returns an ID; `bb_list_inbox`/`bb_get_inbox_message` recover answers). See the full
tool catalog in [04-components.md](04-components.md).

## Level 6 — A single record mutation (smallest state unit)
One row in the portal DB (Observation/Hypothesis/Finding/Asset/Endpoint/Identity/…). A mutation is
only "done" when it moves the owning work item out of its ready state. Records carry `claimed_by`/
`claimed_at` for the claim protocol and `status` for lifecycle position. This is the atom the whole
stack exists to write correctly.

---

## The altitude map (one glance)
```text
Lifecycle (02)  ─►  Queue loop (L0)  ─►  Dispatch+handoff (L2)  ─►  Specialist SOP (L3)
                                                                        │
                                             tool call (L5)  ◄──────────┘
                                                  │
                                          record mutation (L6)
```
