---
name: bb-huge-sops
description: Use when a bb-huge hunt needs a repeatable session start, anomaly capture, finding resume, session handoff, pre-hunt context check, or report-preparation procedure.
---

# bb-huge Standard Operating Procedures

These SOPs inherit the scope/evidence contract in `../SKILL.md`.

## SOP-0 — Scheduled or automated mission start

1. Load the assigned mission and its program identifier.
2. Read `bb_get_program_brief(program_id)` and `PROGRESS.md` before target actions.
3. Apply the normal scope/policy gates; scheduling never expands authorization.
4. Resume from the persisted `next_action` or create one through SOP-1.

## SOP-1 — New target / session start

1. Locate/create the program only from the operator/platform-provided target context.
2. `bb_get_program_brief(program_id)`.
3. `bb_session_resume(...)` for Portal changes, plus `PROGRESS.md` for the work cursor.
4. Apply answered operator requests relevant to the active branch.
5. Determine field and current identity/session requirements.
6. Check existing work for the target/workflow.
7. Query only the memory/recon slice needed by the assigned task.
8. If program context is incomplete, run SOP-5.
9. State one paragraph: scope/workflow, prior evidence, active hypothesis, next action.

Optional accelerators such as Graphify or external specialist skills may be used when installed, but
are not prerequisites.

## SOP-2 — Anomaly / candidate found

1. Re-check program brief/scope for the exact action/asset.
2. `bb_check_existing_work(...)`.
3. Choose the truthful state:
   - observation = artifact/weak signal;
   - hypothesis = falsifiable claim;
   - finding candidate only after current evaluation supports promotion.
4. Attach the smallest native evidence artifact immediately.
5. Record the bounded test run if supported.
6. Write one exact missing proof or next action; do not jump directly to report prose.

## SOP-3 — Resume previous work

1. Load the record and latest draft/evaluation only if relevant.
2. Read linked evidence, not the whole history.
3. Summarize: invariant, current verdict, evidence, missing proof/blocker.
4. Execute the persisted `next_action` unless new program/scope information invalidates it.

## SOP-4 — End/yield/compaction

1. Ensure every meaningful signal has the correct evidence state.
2. Close/annotate abandoned hypotheses with the falsification reason.
3. Release unowned/failed work claims.
4. Update `PROGRESS.md` with the current goal, completed work, decisions, open questions,
   blockers, next action, and critical references. Do not retain a transcript or detailed attempt history.
5. Capture only reusable novelty in `context/MEMORY.md`; do not duplicate raw session logs.

## SOP-5 — Pre-hunt context

Use existing platform/program data first. Ask the operator only for information that materially
changes authorization or the next test and is not already available.

Required context:
- exact in-scope assets / exclusions;
- allowed/prohibited testing methods and rate constraints;
- authorization window if applicable;
- test-account/self-registration policy;
- available controlled roles/tenants/sessions;
- any source/mobile/binary artifact the program explicitly supplies.

Persist answers in the program context so future sessions do not re-ask.

## SOP-6 — Report preparation

1. Run current technical evaluation on the candidate.
2. Verify reproducibility from a clean state using minimal controlled impact.
3. Confirm duplicate/root-cause status.
4. Separate demonstrated impact from theoretical downstream risk.
5. Create a versioned draft using the platform-specific report reference.
6. External submission/follow-up remains operator-gated.
