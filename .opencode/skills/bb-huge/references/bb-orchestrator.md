# bb-orchestrator — routing, ownership, and evidence coordination

Use when bb-huge must choose a specialist/reference, coordinate multiple branches, or merge evidence
from several workers. `SKILL.md` remains the authority for scope and evidence states.

## Routing order

Route by the next decision, not by every capability that might be useful.

| Current need | Load / owner |
|---|---|
| initialize program/workspace | `core/init.md` |
| clarify scope/policy | `references/bb-standards.md` + program brief |
| map web surface | `references/bb-recon.md` |
| sharpen/rank hypotheses | `references/hunt-engine.md`, `references/hypothesis-recipes.md` |
| authenticated browser/session work | `core/browser.md`, `references/bb-browser-and-sessions.md` |
| authz-focused branch | `references/playbooks/authz-sweep.md` |
| API/GraphQL branch | `references/playbooks/api-assessment.md` |
| eligibility/technical validation | `references/vulnerability-evaluation.md` |
| report preparation | platform report reference + templates |
| parallel independent branches | `references/bb-multiagent-orchestration.md` |
| mobile/binary/source | matching field methodology |

External `.opencode/agents/*`, rule packs, Graphify, or script-library skills are optional. If they are
available, use them as accelerators; if absent, dispatch the same bounded hypothesis using the
package-local recipes and evidence contract.

## Session initialization

For a known program:

1. `bb_get_program_brief(program_id)`.
2. `bb_session_resume(...)` for Portal changes and `PROGRESS.md` for the work cursor.
3. apply answered operator requests relevant to this program/branch.
4. verify current field, scope/policy, and identity/session.
5. `bb_check_existing_work(...)` for the intended workflow/hypothesis.
6. load one reference that supports the next action.

Avoid multi-call orientation when the program brief already contains the needed data.

## Ownership model

One hypothesis/record has one active owner. Before dispatching:
- claim/check the work item;
- send a narrow packet using `hypothesis-recipes.md` Recipe J;
- exclude raw credentials and unrelated evidence;
- define the branch stop condition and required return artifacts.

Parallelize only independent hypotheses/surfaces. A default ceiling of three active workers is a
context-quality constraint, not a throughput target.

## Evidence aggregation

Merge by proof, not by agent consensus.

- weak artifact → observation;
- falsifiable claim → hypothesis;
- validated invariant violation with impact → finding candidate;
- report text never upgrades technical confidence on its own.

When two workers hit the same root cause, merge evidence into the existing record and note the
additional reproduction rather than creating a duplicate.

## Conflict handling

### Scope unclear
Pause target-network execution for that branch. Resolve canonical scope or ask the operator once.
Do not “log a finding just in case” as a substitute for authorization.

### Severity disagreement
Keep technical validity and impact facts. Mark severity/eligibility provisional until the current
evaluation profile/program rules resolve it. Do not choose the higher label merely because tools
disagree.

### Scanner vs. manual result
Scanner output is a lead. Prefer reproducible causal evidence. Preserve the scanner artifact only if
it helps reproduce or explain the branch.

### Two plausible explanations
Use the result-disambiguation recipe; run one bounded test designed to separate the explanations.
Do not average them or escalate both.

## Continuity handoff

A worker/lead should persist only what the next agent needs:
- exact target/workflow;
- identity label/role, never raw secret in the handoff;
- hypothesis and expected invariant;
- control/variant evidence refs;
- current verdict;
- last decision;
- one exact next action or blocker.

The next agent resumes from that `next_action` rather than replaying the whole session.

## End-of-session quality check

Before yielding:
- every meaningful signal has the correct evidence state;
- negative hypotheses are closed with the reason;
- confirmed candidates have required evidence refs;
- open branches have an owner or are released/parked;
- `PROGRESS.md` contains one executable next action; active branch details live in Portal records;
- no external submission or operator-gated action was taken without approval.
